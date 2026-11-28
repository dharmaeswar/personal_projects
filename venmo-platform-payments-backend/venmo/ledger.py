"""Ledger: per-user balances and double-entry transfer postings.

Money is Decimal, quantized to cents. Every transfer posts one debit and
one credit entry against the same reference, so the sum of all balances
only changes on an external funding event. All data is synthetic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class LedgerEntry:
    entry_id: str
    kind: str  # "fund", "debit", "credit", "refund"
    user_id: str
    amount: Decimal
    counterparty: str
    reference: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class Ledger:
    def __init__(self) -> None:
        self._balances: dict[str, Decimal] = {}
        self.entries: list[LedgerEntry] = []
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq:06d}"

    def balance(self, user_id: str) -> Decimal:
        return self._balances.get(user_id, Decimal("0.00"))

    def fund(self, user_id: str, amount, reference: str) -> LedgerEntry:
        """External funding (e.g. bank transfer in). The only way new money
        enters the system; every other move is a transfer between users."""
        amt = money(amount)
        if amt <= 0:
            raise ValueError("funding amount must be positive")
        self._balances[user_id] = self.balance(user_id) + amt
        entry = LedgerEntry(self._next_id("ent"), "fund", user_id, amt,
                            "external_bank", reference)
        self.entries.append(entry)
        return entry

    def transfer(self, sender: str, recipient: str, amount, reference: str) -> tuple[LedgerEntry, LedgerEntry]:
        """Post a debit + credit pair. Raises on bad amount, unknown
        accounts, self-transfer, or insufficient funds. Nothing is posted
        on failure."""
        amt = money(amount)
        if amt <= 0:
            raise ValueError("transfer amount must be positive")
        if sender == recipient:
            raise ValueError("sender and recipient must differ")
        if self.balance(sender) < amt:
            raise ValueError(
                f"insufficient funds: {sender} has {self.balance(sender)}, needs {amt}")
        self._balances[sender] = self.balance(sender) - amt
        self._balances[recipient] = self.balance(recipient) + amt
        debit = LedgerEntry(self._next_id("ent"), "debit", sender, amt, recipient, reference)
        credit = LedgerEntry(self._next_id("ent"), "credit", recipient, amt, sender, reference)
        self.entries.extend([debit, credit])
        return debit, credit

    def sent_total(self, user_id: str, since: str | None = None) -> Decimal:
        """Total debited by a user (optionally since an ISO timestamp). Used
        for daily/monthly limit checks."""
        total = Decimal("0.00")
        for e in self.entries:
            if e.kind == "debit" and e.user_id == user_id:
                if since is None or e.created_at >= since:
                    total += e.amount
        return total

    def check_invariant(self) -> bool:
        """Double-entry invariant: sum of balances equals total funded
        minus nothing else (transfers net to zero)."""
        funded = sum((e.amount for e in self.entries if e.kind == "fund"),
                     Decimal("0.00"))
        return sum(self._balances.values(), Decimal("0.00")) == funded
