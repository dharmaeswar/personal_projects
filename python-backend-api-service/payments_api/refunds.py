"""Refund experience for installment loans: clear, fast, reliable refunds.

A merchant refund against a pay-over-time loan has to answer three customer
questions plainly: how much came back, what it did to the remaining balance,
and whether any money is owed back to the customer. This module models that:

- A refund is validated (positive integer cents, known reason) and capped:
  cumulative refunds can never exceed the loan principal, so a retried or
  duplicated merchant webhook cannot refund the same purchase twice.
- The refund first reduces the remaining balance. Any part beyond the
  remaining balance (the customer already paid more than is now owed) is
  recorded as customer credit to be returned, never silently dropped.
- Every refund carries a plain-language explanation and a status timeline
  (received -> processed) so a customer-facing surface can show exactly
  where the refund stands.
- Refund creation is idempotent on a caller-supplied key: a retry returns
  the original refund instead of applying the money movement twice.

All money is integer cents. All data is synthetic; no real refund moves.
"""

from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, field

from .models import Loan, ValidationError

REFUND_REASONS = (
    "returned_item",
    "merchant_cancelled",
    "duplicate_charge",
    "price_adjustment",
    "other",
)


def _dollars(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


def validate_refund(payload: dict) -> dict:
    """Validate a refund payload. Returns a cleaned dict or raises."""
    if not isinstance(payload, dict):
        raise ValidationError("request body must be a JSON object")
    amount = payload.get("amount_cents")
    reason = payload.get("reason", "other")
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise ValidationError("amount_cents must be an integer number of cents")
    if amount <= 0:
        raise ValidationError("amount_cents must be positive")
    if reason not in REFUND_REASONS:
        raise ValidationError(
            "reason must be one of: " + ", ".join(REFUND_REASONS)
        )
    return {"amount_cents": amount, "reason": reason}


@dataclass
class Refund:
    id: str
    loan_id: str
    amount_cents: int
    reason: str
    balance_reduction_cents: int
    customer_credit_cents: int
    remaining_balance_cents: int
    loan_status: str
    status: str = "processed"
    timeline: list[dict] = field(default_factory=list)

    @property
    def explanation(self) -> str:
        parts = [f"A refund of {_dollars(self.amount_cents)} was processed."]
        if self.balance_reduction_cents:
            parts.append(
                f"Your remaining balance was reduced by "
                f"{_dollars(self.balance_reduction_cents)} to "
                f"{_dollars(self.remaining_balance_cents)}."
            )
        if self.customer_credit_cents:
            parts.append(
                f"You had already paid more than the new balance, so "
                f"{_dollars(self.customer_credit_cents)} will be returned to you."
            )
        if self.loan_status == "refunded":
            parts.append("This loan is now fully refunded and closed.")
        elif self.loan_status == "paid_off":
            parts.append("This loan is now paid off and closed.")
        return " ".join(parts)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "loan_id": self.loan_id,
            "amount_cents": self.amount_cents,
            "reason": self.reason,
            "status": self.status,
            "balance_reduction_cents": self.balance_reduction_cents,
            "customer_credit_cents": self.customer_credit_cents,
            "remaining_balance_cents": self.remaining_balance_cents,
            "loan_status": self.loan_status,
            "explanation": self.explanation,
            "timeline": list(self.timeline),
        }


class RefundStore:
    """Thread-safe refund store; applies refunds to loans exactly once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._refunds: dict[str, Refund] = {}
        self._by_loan: dict[str, list[str]] = {}
        self._by_key: dict[str, str] = {}
        self._counter = itertools.count(1)

    def create(
        self, loan: Loan, cleaned: dict, idempotency_key: str | None = None
    ) -> tuple[Refund, bool]:
        """Apply a refund to a loan. Returns (refund, created).

        A repeated idempotency key returns the original refund with
        created=False and moves no money a second time.
        """
        with self._lock:
            if idempotency_key and idempotency_key in self._by_key:
                return self._refunds[self._by_key[idempotency_key]], False
            amount = cleaned["amount_cents"]
            refundable = loan.principal_cents - loan.refunded_cents
            if amount > refundable:
                raise ValidationError(
                    f"amount_cents exceeds the refundable amount of "
                    f"{refundable} cents for loan {loan.id}"
                )
            total_due = sum(s["installment_cents"] for s in loan.schedule)
            remaining_before = total_due - loan.paid_cents - loan.refunded_cents
            balance_reduction = min(amount, max(remaining_before, 0))
            customer_credit = amount - balance_reduction

            loan.refunded_cents += amount
            loan.customer_credit_cents += customer_credit
            remaining_after = remaining_before - balance_reduction
            if remaining_after == 0:
                loan.status = (
                    "refunded"
                    if loan.refunded_cents == loan.principal_cents
                    else "paid_off"
                )

            refund = Refund(
                id=f"refund_{next(self._counter):06d}",
                loan_id=loan.id,
                amount_cents=amount,
                reason=cleaned["reason"],
                balance_reduction_cents=balance_reduction,
                customer_credit_cents=customer_credit,
                remaining_balance_cents=remaining_after,
                loan_status=loan.status,
                timeline=[
                    {"step": 1, "status": "received",
                     "detail": "Refund received from the merchant."},
                    {"step": 2, "status": "processed",
                     "detail": "Refund applied to the loan balance."},
                ],
            )
            self._refunds[refund.id] = refund
            self._by_loan.setdefault(loan.id, []).append(refund.id)
            if idempotency_key:
                self._by_key[idempotency_key] = refund.id
            return refund, True

    def get(self, refund_id: str) -> Refund | None:
        with self._lock:
            return self._refunds.get(refund_id)

    def for_loan(self, loan: Loan) -> dict:
        """Customer-facing refund summary for one loan."""
        with self._lock:
            refunds = [self._refunds[i] for i in self._by_loan.get(loan.id, [])]
            total_due = sum(s["installment_cents"] for s in loan.schedule)
            return {
                "loan_id": loan.id,
                "loan_status": loan.status,
                "refund_count": len(refunds),
                "total_refunded_cents": loan.refunded_cents,
                "refundable_cents": loan.principal_cents - loan.refunded_cents,
                "customer_credit_cents": loan.customer_credit_cents,
                "remaining_balance_cents": (
                    total_due - loan.paid_cents - loan.refunded_cents
                ),
                "refunds": [r.to_dict() for r in refunds],
            }
