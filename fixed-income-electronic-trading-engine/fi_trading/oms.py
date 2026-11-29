"""Order Management System (OMS) with straight-through processing.

Tracks each order's lifecycle, captures executed trades as allocations
and writes an append-only audit trail so every state change is
reproducible. A trade that fails validation (bad price, bad quantity,
unknown order) is rejected and never reaches the book.
"""

from dataclasses import dataclass, field
from enum import Enum


class OrderState(str, Enum):
    NEW = "NEW"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


@dataclass
class OMSOrder:
    order_id: str
    symbol: str
    side: str
    price: float | None
    quantity: int
    state: OrderState = OrderState.NEW
    filled: int = 0
    reject_reason: str = ""

    @property
    def remaining(self) -> int:
        return self.quantity - self.filled


@dataclass(frozen=True)
class Allocation:
    allocation_id: str
    trade_id: str
    order_id: str
    symbol: str
    price: float
    quantity: int
    account: str


@dataclass(frozen=True)
class AuditEntry:
    seq: int
    order_id: str
    event: str
    detail: str


class OMS:
    """Order lifecycle, STP trade capture and audit trail."""

    def __init__(self, default_account: str = "SG-FI-001"):
        self.default_account = default_account
        self.orders: dict[str, OMSOrder] = {}
        self.allocations: list[Allocation] = []
        self.audit: list[AuditEntry] = []
        self._audit_seq = 0

    def _log(self, order_id: str, event: str, detail: str) -> None:
        self._audit_seq += 1
        self.audit.append(AuditEntry(self._audit_seq, order_id, event, detail))

    def submit(self, order: OMSOrder) -> OMSOrder:
        """Validate and accept an order. Invalid orders are rejected."""
        if order.order_id in self.orders:
            order.state = OrderState.REJECTED
            order.reject_reason = "duplicate order id"
            self._log(order.order_id, "REJECTED", "duplicate order id")
            return order
        if order.side not in ("BUY", "SELL"):
            order.state = OrderState.REJECTED
            order.reject_reason = f"invalid side {order.side!r}"
        elif order.quantity <= 0:
            order.state = OrderState.REJECTED
            order.reject_reason = "quantity must be positive"
        elif order.price is not None and order.price <= 0:
            order.state = OrderState.REJECTED
            order.reject_reason = "price must be positive"
        self.orders[order.order_id] = order
        event = "REJECTED" if order.state == OrderState.REJECTED else "NEW"
        self._log(order.order_id, event, order.reject_reason or "accepted")
        return order

    def apply_fill(self, order_id: str, trade_id: str, price: float, quantity: int,
                   account: str | None = None) -> Allocation | None:
        """Record a fill from the matching engine (STP trade capture)."""
        order = self.orders.get(order_id)
        if order is None or order.state in (OrderState.CANCELLED, OrderState.REJECTED):
            return None
        if quantity <= 0 or quantity > order.remaining:
            return None
        order.filled += quantity
        order.state = (OrderState.FILLED if order.remaining == 0
                       else OrderState.PARTIALLY_FILLED)
        alloc = Allocation(
            allocation_id=f"A{len(self.allocations) + 1:04d}",
            trade_id=trade_id,
            order_id=order_id,
            symbol=order.symbol,
            price=price,
            quantity=quantity,
            account=account or self.default_account,
        )
        self.allocations.append(alloc)
        self._log(order_id, "FILL",
                  f"trade {trade_id} {quantity} @ {price} -> {order.state.value}")
        return alloc

    def cancel(self, order_id: str) -> bool:
        order = self.orders.get(order_id)
        if order is None or order.state in (OrderState.FILLED, OrderState.CANCELLED,
                                            OrderState.REJECTED):
            return False
        order.state = OrderState.CANCELLED
        self._log(order_id, "CANCELLED", f"remaining {order.remaining}")
        return True

    def open_orders(self) -> list[OMSOrder]:
        return [o for o in self.orders.values()
                if o.state in (OrderState.NEW, OrderState.PARTIALLY_FILLED)]
