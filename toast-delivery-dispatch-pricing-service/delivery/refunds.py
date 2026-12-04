"""Refunds and money movement: compute what is owed back and record it.

Rules: cancel before pickup refunds the full delivery fee and the full
food subtotal; cancel after pickup refunds 50% of the delivery fee and
the full food subtotal (the food is already being carried); a delivered
order refunds no delivery fee — food issues go through a separate
item-issue refund of the named items. Every refund carries an idempotency
key, so a retried request returns the original refund instead of paying
twice. All amounts are integer cents.
"""
from dataclasses import dataclass, field


@dataclass
class Refund:
    refund_id: str
    order_id: str
    idempotency_key: str
    delivery_fee_refund_cents: int
    food_refund_cents: int
    reason: str

    @property
    def total_cents(self) -> int:
        return self.delivery_fee_refund_cents + self.food_refund_cents

    def as_dict(self) -> dict:
        return {
            "refund_id": self.refund_id,
            "order_id": self.order_id,
            "idempotency_key": self.idempotency_key,
            "delivery_fee_refund_cents": self.delivery_fee_refund_cents,
            "food_refund_cents": self.food_refund_cents,
            "total_cents": self.total_cents,
            "reason": self.reason,
        }


def compute_refund(status: str, delivery_fee_cents: int,
                   food_subtotal_cents: int,
                   item_issue_cents: int = 0) -> tuple:
    """Return (delivery_fee_refund, food_refund) in cents for a status."""
    if status in ("CREATED", "QUOTED", "ASSIGNED"):
        return delivery_fee_cents, food_subtotal_cents
    if status in ("PICKED_UP", "EN_ROUTE"):
        return delivery_fee_cents // 2, food_subtotal_cents
    if status == "DELIVERED":
        if item_issue_cents < 0 or item_issue_cents > food_subtotal_cents:
            raise ValueError("item_issue_cents out of range")
        return 0, item_issue_cents
    raise ValueError(f"cannot refund an order in status {status}")


class RefundLedger:
    """Idempotent refund store: same key returns the same refund, never a second."""

    def __init__(self):
        self._by_key: dict = {}
        self._refunds: list = []

    def issue(self, refund_id: str, order_id: str, idempotency_key: str,
              status: str, delivery_fee_cents: int,
              food_subtotal_cents: int, reason: str,
              item_issue_cents: int = 0) -> Refund:
        if idempotency_key in self._by_key:
            return self._by_key[idempotency_key]
        fee_refund, food_refund = compute_refund(
            status, delivery_fee_cents, food_subtotal_cents, item_issue_cents)
        refund = Refund(refund_id=refund_id, order_id=order_id,
                        idempotency_key=idempotency_key,
                        delivery_fee_refund_cents=fee_refund,
                        food_refund_cents=food_refund, reason=reason)
        self._by_key[idempotency_key] = refund
        self._refunds.append(refund)
        return refund

    def all_refunds(self) -> list:
        return list(self._refunds)

    def total_refunded_cents(self) -> int:
        return sum(r.total_cents for r in self._refunds)
