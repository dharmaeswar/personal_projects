"""Billing reconciliation: match 835 remittance lines against 837 claims.

For each claim with a posted remittance, the engine decides:
- paid in full (paid == billed),
- underpaid (0 < paid < billed),
- denied (remittance line denied, or paid 0 with an adjustment reason),
- unmatched (remittance references a claim id the store has never seen).

The report totals billed, paid, and outstanding amounts in cents and lists
every exception with its reason, so a billing team can work the queue
instead of trusting a silent match.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Claim, ClaimStatus, RemittanceLine


@dataclass
class ReconciliationEntry:
    claim_id: str
    billed_cents: int
    paid_cents: int
    status: ClaimStatus
    reason: str = ""


@dataclass
class ReconciliationReport:
    entries: list[ReconciliationEntry] = field(default_factory=list)
    unmatched_remittances: list[str] = field(default_factory=list)

    @property
    def total_billed_cents(self) -> int:
        return sum(e.billed_cents for e in self.entries)

    @property
    def total_paid_cents(self) -> int:
        return sum(e.paid_cents for e in self.entries)

    @property
    def total_outstanding_cents(self) -> int:
        return self.total_billed_cents - self.total_paid_cents

    @property
    def exception_count(self) -> int:
        return sum(1 for e in self.entries if e.status in (ClaimStatus.UNDERPAID, ClaimStatus.DENIED))


def reconcile(
    claims: dict[str, Claim], remittances: list[RemittanceLine]
) -> ReconciliationReport:
    report = ReconciliationReport()
    for rem in remittances:
        claim = claims.get(rem.claim_id)
        if claim is None:
            report.unmatched_remittances.append(rem.claim_id)
            continue
        billed = claim.total_charge_cents
        if rem.denied or (rem.paid_cents == 0 and rem.adjustment_reason):
            status, reason = ClaimStatus.DENIED, rem.adjustment_reason or "denied with no reason given"
        elif rem.paid_cents >= billed:
            status, reason = ClaimStatus.PAID_IN_FULL, ""
        elif rem.paid_cents > 0:
            status = ClaimStatus.UNDERPAID
            reason = rem.adjustment_reason or f"paid {rem.paid_cents} of {billed} cents"
        else:
            status, reason = ClaimStatus.DENIED, "paid 0 with no adjustment reason"
        claim.status = status
        report.entries.append(
            ReconciliationEntry(
                claim_id=claim.claim_id,
                billed_cents=billed,
                paid_cents=rem.paid_cents,
                status=status,
                reason=reason,
            )
        )
    return report
