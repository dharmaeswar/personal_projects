"""Bank-rails origination ledger: idempotent ACH-shaped transfers.

Added Dec 11, 2026 for the Block Software Engineer, Bank Rails role
(Greenhouse 5509033008, Seattle): the origination side behind the
validator and rail router — the systems that move money between a
platform and bank partners, where every transfer has to be sent once,
reconciled, and accounted for.

What this models, with synthetic data only:

- **Idempotent origination** — a transfer is submitted under an
  idempotency key. Replaying the same key with the same payload
  returns the original receipt and never moves money twice; replaying
  it with a *different* payload is a conflict, not a second transfer.
- **Lifecycle** — PENDING -> SENT (in a batch to a bank partner) ->
  SETTLED, with RETURNED (bank return, e.g. R01 insufficient funds,
  R03 no account) and REVERSED (offsetting entry, created once) as
  the failure paths. Illegal transitions raise instead of corrupting
  state.
- **Batch file with control totals** — pending transfers are grouped
  into a fixed-width, file-based batch (header, entries, control
  record) carrying entry count, debit/credit totals in cents, and a
  routing-number hash total, so the receiving bank can prove nothing
  was dropped or altered in transit. This is a simplified shape for
  engineering practice, not a Nacha-compliant file.
- **Acknowledgement reconciliation** — the bank's ack lines are
  matched back to the batch; missing, unexpected, and
  amount-mismatched entries are reported as breaks, never silently
  dropped.
- **Account-link verification** — micro-deposit style verification:
  two small credits are issued and the account is verified only when
  the customer reports both amounts back exactly, within an attempt
  limit.

No bank, payment network, or external system is contacted. Amounts
are integer cents throughout; floats never touch money.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from .rails import aba_routing_ok

# Simplified bank return-reason shapes (code -> plain meaning).
RETURN_REASONS = {
    "R01": "insufficient funds",
    "R02": "account closed",
    "R03": "no account / unable to locate account",
    "R04": "invalid account number",
    "R07": "authorization revoked by customer",
    "R10": "customer advises not authorized",
    "R29": "corporate customer advises not authorized",
}

PENDING, SENT, SETTLED, RETURNED, REVERSED = (
    "PENDING", "SENT", "SETTLED", "RETURNED", "REVERSED",
)

# Legal lifecycle transitions; anything else is a bug, not a state.
_TRANSITIONS = {
    PENDING: {SENT},
    SENT: {SETTLED, RETURNED},
    SETTLED: {RETURNED, REVERSED},
    RETURNED: set(),
    REVERSED: set(),
}


class BankRailsError(ValueError):
    """Validation, idempotency-conflict, or lifecycle error."""


@dataclass(frozen=True)
class TransferInstruction:
    """One money movement to originate to a bank account."""

    direction: str          # "credit" (pay out) or "debit" (pull in)
    amount_cents: int       # positive integer cents; never a float
    routing_number: str     # 9-digit ABA routing number
    account_number: str     # digits only, 4-17 chars (shape check)
    account_type: str = "checking"   # checking | savings
    memo: str = ""

    def validate(self) -> list:
        errors = []
        if self.direction not in ("credit", "debit"):
            errors.append(f"direction must be credit or debit, got {self.direction!r}")
        if not isinstance(self.amount_cents, int) or isinstance(self.amount_cents, bool):
            errors.append("amount_cents must be an integer number of cents")
        elif self.amount_cents <= 0:
            errors.append("amount_cents must be positive")
        if not aba_routing_ok(self.routing_number):
            errors.append("routing_number fails the ABA 3-7-1 checksum")
        acct = re.sub(r"\s", "", self.account_number or "")
        if not re.fullmatch(r"\d{4,17}", acct):
            errors.append("account_number must be 4-17 digits")
        if self.account_type not in ("checking", "savings"):
            errors.append(f"account_type must be checking or savings, got {self.account_type!r}")
        return errors

    def fingerprint(self) -> str:
        raw = "|".join([
            self.direction, str(self.amount_cents), self.routing_number,
            re.sub(r"\s", "", self.account_number), self.account_type,
            self.memo,
        ])
        return hashlib.sha256(raw.encode()).hexdigest()


@dataclass
class Transfer:
    transfer_id: str
    instruction: TransferInstruction
    idempotency_key: str
    status: str = PENDING
    batch_id: str = ""
    return_code: str = ""
    reversal_of: str = ""       # set on the offsetting entry
    reversed_by: str = ""       # set on the original once reversed
    events: list = field(default_factory=list)

    def _move(self, new_status: str, note: str = "") -> None:
        if new_status not in _TRANSITIONS[self.status]:
            raise BankRailsError(
                f"transfer {self.transfer_id}: {self.status} -> {new_status} "
                "is not a legal transition")
        self.events.append(f"{self.status}->{new_status}" + (f" ({note})" if note else ""))
        self.status = new_status


class OriginationLedger:
    """In-memory origination ledger with idempotent submission.

    Models the send-once guarantee: the idempotency key, not the
    caller's retry behaviour, decides whether money moves.
    """

    def __init__(self) -> None:
        self._by_id: dict = {}
        self._by_key: dict = {}
        self._seq = 0

    def submit(self, instruction: TransferInstruction,
               idempotency_key: str) -> Transfer:
        if not idempotency_key:
            raise BankRailsError("an idempotency_key is required")
        errors = instruction.validate()
        if errors:
            raise BankRailsError("; ".join(errors))
        existing = self._by_key.get(idempotency_key)
        if existing is not None:
            if existing.instruction.fingerprint() != instruction.fingerprint():
                raise BankRailsError(
                    f"idempotency key {idempotency_key!r} was already used "
                    "with a different payload")
            return existing          # replay: original receipt, no new money
        self._seq += 1
        transfer = Transfer(
            transfer_id=f"TRF-{self._seq:06d}",
            instruction=instruction,
            idempotency_key=idempotency_key,
        )
        transfer.events.append("created PENDING")
        self._by_id[transfer.transfer_id] = transfer
        self._by_key[idempotency_key] = transfer
        return transfer

    def get(self, transfer_id: str) -> Transfer:
        try:
            return self._by_id[transfer_id]
        except KeyError:
            raise BankRailsError(f"unknown transfer {transfer_id!r}") from None

    def pending(self) -> list:
        return [t for t in self._by_id.values() if t.status == PENDING]

    def mark_sent(self, transfer_ids: list, batch_id: str) -> None:
        for tid in transfer_ids:
            transfer = self.get(tid)
            transfer._move(SENT, f"batch {batch_id}")
            transfer.batch_id = batch_id

    def settle(self, transfer_id: str) -> Transfer:
        transfer = self.get(transfer_id)
        transfer._move(SETTLED)
        return transfer

    def apply_return(self, transfer_id: str, return_code: str) -> Transfer:
        """Bank returns a sent/settled transfer (R01, R03, ...)."""
        code = (return_code or "").upper()
        if code not in RETURN_REASONS:
            raise BankRailsError(f"unknown return code {return_code!r}")
        transfer = self.get(transfer_id)
        transfer._move(RETURNED, f"{code} {RETURN_REASONS[code]}")
        transfer.return_code = code
        return transfer

    def reverse(self, transfer_id: str, idempotency_key: str) -> Transfer:
        """Create the offsetting entry for a settled transfer, once."""
        original = self.get(transfer_id)
        if original.reversed_by:
            existing = self._by_key.get(idempotency_key)
            if existing is not None and existing.transfer_id == original.reversed_by:
                return existing      # replay of the same reversal
            raise BankRailsError(
                f"transfer {transfer_id} was already reversed by "
                f"{original.reversed_by}")
        if original.status != SETTLED:
            raise BankRailsError(
                f"only a SETTLED transfer can be reversed, "
                f"{transfer_id} is {original.status}")
        ins = original.instruction
        offset = TransferInstruction(
            direction="debit" if ins.direction == "credit" else "credit",
            amount_cents=ins.amount_cents,
            routing_number=ins.routing_number,
            account_number=ins.account_number,
            account_type=ins.account_type,
            memo=f"reversal of {transfer_id}",
        )
        reversal = self.submit(offset, idempotency_key)
        reversal.reversal_of = transfer_id
        reversal._move(SENT, "reversal")
        reversal._move(SETTLED, "reversal")
        original.reversed_by = reversal.transfer_id
        original._move(REVERSED, f"by {reversal.transfer_id}")
        return reversal

    def totals(self) -> dict:
        """Accounted totals by status and direction, in cents."""
        out: dict = {}
        for t in self._by_id.values():
            key = (t.status, t.instruction.direction)
            out[key] = out.get(key, 0) + t.instruction.amount_cents
        return out


# ---------------------------------------------------------------------------
# Batch file (fixed-width, file-based protocol shape) + ack reconciliation
# ---------------------------------------------------------------------------

@dataclass
class BatchFile:
    batch_id: str
    records: list            # fixed-width text records, header..control
    entry_count: int
    debit_total_cents: int
    credit_total_cents: int
    hash_total: int          # sum of 8-digit routing prefixes, mod 10^10

    def render(self) -> str:
        return "\n".join(self.records) + "\n"


def build_batch(batch_id: str, transfers: list) -> BatchFile:
    """Group transfers into one file-based batch with control totals.

    Record shapes (simplified, fixed width):
      H<batch_id:16><entry_count:6>
      E<transfer_id:12><C|D><routing:9><account:17><amount_cents:12>
      T<entry_count:6><debit_total:14><credit_total:14><hash_total:10>
    """
    if not transfers:
        raise BankRailsError("cannot build an empty batch")
    records = [f"H{batch_id:<16}{len(transfers):06d}"]
    debit = credit = hash_total = 0
    for t in transfers:
        ins = t.instruction
        code = "C" if ins.direction == "credit" else "D"
        records.append(
            f"E{t.transfer_id:<12}{code}{ins.routing_number}"
            f"{re.sub(r' ', '', ins.account_number):<17}"
            f"{ins.amount_cents:012d}")
        if ins.direction == "credit":
            credit += ins.amount_cents
        else:
            debit += ins.amount_cents
        hash_total += int(ins.routing_number[:8])
    hash_total %= 10 ** 10
    records.append(
        f"T{len(transfers):06d}{debit:014d}{credit:014d}{hash_total:010d}")
    return BatchFile(batch_id, records, len(transfers), debit, credit,
                     hash_total)


def reconcile_ack(batch: BatchFile, transfers: list, ack_lines: list) -> dict:
    """Match a bank acknowledgement back to the batch that was sent.

    ``ack_lines`` are ``(transfer_id, amount_cents)`` pairs the bank
    confirms receiving. Returns matched ids plus the three break
    types; a break is reported, never silently dropped.
    """
    sent = {t.transfer_id: t.instruction.amount_cents for t in transfers}
    acked: dict = {}
    duplicates = []
    for tid, amount in ack_lines:
        if tid in acked:
            duplicates.append(tid)
        acked[tid] = amount
    matched, missing, mismatched = [], [], []
    for tid, amount in sent.items():
        if tid not in acked:
            missing.append(tid)
        elif acked[tid] != amount:
            mismatched.append((tid, amount, acked[tid]))
        else:
            matched.append(tid)
    unexpected = [tid for tid in acked if tid not in sent]
    return {
        "batch_id": batch.batch_id,
        "matched": sorted(matched),
        "missing_in_ack": sorted(missing),
        "unexpected_in_ack": sorted(unexpected),
        "amount_mismatches": sorted(mismatched),
        "duplicate_ack_lines": sorted(duplicates),
        "clean": not (missing or unexpected or mismatched or duplicates),
    }


# ---------------------------------------------------------------------------
# Account-link verification (micro-deposit shape)
# ---------------------------------------------------------------------------

class AccountLinkVerification:
    """Verify a linked bank account by two micro-deposit amounts.

    The platform sends two small credits; the customer reports the
    amounts back. Verified only on an exact match of both, within
    ``max_attempts`` tries — after that the link is locked and must
    be restarted, so guessing is bounded.
    """

    def __init__(self, routing_number: str, account_number: str,
                 micro_amounts_cents: tuple, max_attempts: int = 3) -> None:
        probe = TransferInstruction(
            "credit", 1, routing_number, account_number)
        errors = [e for e in probe.validate() if "amount" not in e]
        if errors:
            raise BankRailsError("; ".join(errors))
        if len(micro_amounts_cents) != 2 or any(
                not isinstance(a, int) or a <= 0 or a >= 100
                for a in micro_amounts_cents):
            raise BankRailsError(
                "micro-deposits must be two positive amounts under $1.00")
        self.routing_number = routing_number
        self.account_number = account_number
        self._expected = tuple(sorted(micro_amounts_cents))
        self.max_attempts = max_attempts
        self.attempts = 0
        self.verified = False
        self.locked = False

    def confirm(self, reported_cents: tuple) -> bool:
        if self.verified:
            return True
        if self.locked:
            raise BankRailsError(
                "verification is locked after too many attempts; restart the link")
        self.attempts += 1
        if tuple(sorted(reported_cents)) == self._expected:
            self.verified = True
            return True
        if self.attempts >= self.max_attempts:
            self.locked = True
        return False
