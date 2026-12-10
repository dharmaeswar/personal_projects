"""Disputes and refund-resolution workflow (added Dec 10, 2026).

Customer-facing dispute handling on top of the payments service, in the
shape of a buy-now-pay-later Disputes Platform: a customer opens a
dispute on a completed payment, adds evidence, the case moves through
review, and it resolves either as a refund (money returns through the
existing idempotent refund path, exactly once) or as denied (no money
moves). Every step publishes an event, lands in the hash-chained audit
trail, and is rendered for the customer as a plain-language status view
the React component in ``frontend/DisputeStatus.jsx`` consumes.

All data is synthetic. No real dispute, refund, or payment is processed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .payments import PaymentService

REASONS = {"item_not_received", "item_not_as_described",
           "duplicate_charge", "unauthorized", "refund_not_received"}
OPEN_STATES = {"open", "under_review"}
TERMINAL_STATES = {"resolved_refund", "resolved_denied", "withdrawn"}

_HEADLINES = {
    "open": "We received your dispute",
    "under_review": "We are reviewing your dispute",
    "resolved_refund": "Your refund is on its way",
    "resolved_denied": "We could not approve this dispute",
    "withdrawn": "You withdrew this dispute",
}
_NEXT_STEPS = {
    "open": "Add any evidence that helps explain what happened.",
    "under_review": "No action needed right now; we will update you here.",
    "resolved_refund": "The refund goes back to your original payment method.",
    "resolved_denied": "You can open a new dispute if you have new evidence.",
    "withdrawn": "No refund will be issued for this dispute.",
}


@dataclass
class Dispute:
    dispute_id: str
    payment_id: str
    opened_by: str
    reason: str
    description: str
    status: str = "open"
    evidence: list = field(default_factory=list)
    timeline: list = field(default_factory=list)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def _log(self, event: str, actor: str) -> None:
        self.timeline.append({
            "event": event, "actor": actor,
            "at": datetime.now(timezone.utc).isoformat()})


class DisputeService:
    """Dispute lifecycle over a PaymentService; one open case per payment."""

    def __init__(self, payments: PaymentService) -> None:
        self.payments = payments
        self.disputes: dict[str, Dispute] = {}
        self._by_idempotency_key: dict[str, str] = {}
        self._seq = 0

    def _get(self, dispute_id: str) -> Dispute:
        dispute = self.disputes.get(dispute_id)
        if dispute is None:
            raise KeyError(f"unknown dispute: {dispute_id}")
        return dispute

    def _record(self, dispute: Dispute, event: str) -> None:
        self.payments.bus.publish(event, dispute.opened_by, {
            "dispute_id": dispute.dispute_id,
            "payment_id": dispute.payment_id, "status": dispute.status})
        self.payments.compliance.record(event, {
            "dispute_id": dispute.dispute_id,
            "payment_id": dispute.payment_id, "status": dispute.status})
        self.payments.obs.count(event)

    def open_dispute(self, payment_id: str, opened_by: str, reason: str,
                     description: str = "",
                     idempotency_key: str | None = None) -> Dispute:
        if idempotency_key and idempotency_key in self._by_idempotency_key:
            return self.disputes[self._by_idempotency_key[idempotency_key]]
        payment = self.payments.payments.get(payment_id)
        if payment is None:
            raise KeyError(f"unknown payment: {payment_id}")
        if payment.status != "completed":
            raise ValueError(
                f"payment {payment_id} is {payment.status}, cannot dispute")
        if opened_by != payment.sender:
            raise ValueError("only the payer can open a dispute on a payment")
        if reason not in REASONS:
            raise ValueError(f"unknown dispute reason: {reason}")
        for existing in self.disputes.values():
            if (existing.payment_id == payment_id
                    and existing.status in OPEN_STATES):
                raise ValueError(
                    f"payment {payment_id} already has open dispute "
                    f"{existing.dispute_id}")
        self._seq += 1
        dispute = Dispute(dispute_id=f"dsp_{self._seq:06d}",
                          payment_id=payment_id, opened_by=opened_by,
                          reason=reason, description=description)
        dispute._log("dispute.opened", opened_by)
        self.disputes[dispute.dispute_id] = dispute
        if idempotency_key:
            self._by_idempotency_key[idempotency_key] = dispute.dispute_id
        self._record(dispute, "dispute.opened")
        return dispute

    def add_evidence(self, dispute_id: str, actor: str, note: str) -> Dispute:
        dispute = self._get(dispute_id)
        if dispute.status not in OPEN_STATES:
            raise ValueError(
                f"dispute {dispute_id} is {dispute.status}, "
                "evidence is closed")
        if not note.strip():
            raise ValueError("evidence note must not be empty")
        dispute.evidence.append({"actor": actor, "note": note})
        dispute._log("dispute.evidence_added", actor)
        self._record(dispute, "dispute.evidence_added")
        return dispute

    def start_review(self, dispute_id: str, actor: str = "ops") -> Dispute:
        dispute = self._get(dispute_id)
        if dispute.status != "open":
            raise ValueError(
                f"dispute {dispute_id} is {dispute.status}, cannot review")
        dispute.status = "under_review"
        dispute._log("dispute.under_review", actor)
        self._record(dispute, "dispute.under_review")
        return dispute

    def resolve(self, dispute_id: str, outcome: str,
                actor: str = "ops") -> Dispute:
        dispute = self._get(dispute_id)
        if dispute.status not in OPEN_STATES:
            raise ValueError(
                f"dispute {dispute_id} is {dispute.status}, already closed")
        if outcome not in {"refund", "denied"}:
            raise ValueError(f"unknown resolution outcome: {outcome}")
        if outcome == "refund":
            # Existing refund path moves money once and refuses a second
            # refund, so a retried resolution cannot double-refund.
            self.payments.refund(dispute.payment_id)
            dispute.status = "resolved_refund"
        else:
            dispute.status = "resolved_denied"
        dispute._log(f"dispute.{dispute.status}", actor)
        self._record(dispute, f"dispute.{dispute.status}")
        return dispute

    def withdraw(self, dispute_id: str, actor: str) -> Dispute:
        dispute = self._get(dispute_id)
        if actor != dispute.opened_by:
            raise ValueError("only the customer who opened it can withdraw")
        if dispute.status not in OPEN_STATES:
            raise ValueError(
                f"dispute {dispute_id} is {dispute.status}, cannot withdraw")
        dispute.status = "withdrawn"
        dispute._log("dispute.withdrawn", actor)
        self._record(dispute, "dispute.withdrawn")
        return dispute

    def customer_status(self, dispute_id: str) -> dict:
        """Plain-language view model for the customer-facing UI."""
        dispute = self._get(dispute_id)
        payment = self.payments.payments[dispute.payment_id]
        return {
            "dispute_id": dispute.dispute_id,
            "payment_id": dispute.payment_id,
            "status": dispute.status,
            "headline": _HEADLINES[dispute.status],
            "next_step": _NEXT_STEPS[dispute.status],
            "amount": str(payment.amount),
            "reason": dispute.reason,
            "evidence_count": len(dispute.evidence),
            "can_add_evidence": dispute.status in OPEN_STATES,
            "timeline": list(dispute.timeline),
        }
