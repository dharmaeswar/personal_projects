"""Pre-trade checks: the gate every order passes before it reaches
the order book or a venue. A failed check rejects the order with a
named reason and the order is never sent; nothing is silently dropped
or auto-corrected. Thresholds are parameters, not hard-coded market
facts.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class OrderRequest:
    cl_ord_id: str
    symbol: str
    side: str  # "BUY" or "SELL"
    quantity: int
    price: float | None = None  # None = market order
    account: str = ""


@dataclass
class PreTradeLimits:
    max_quantity: int = 1_000_000
    max_notional: float = 100_000_000.0
    price_collar_bps: float = 500.0  # limit price within 5% of arrival mid
    restricted_symbols: frozenset = frozenset()


class PreTradeChecks:
    """Runs the checks in a fixed order and records every approved
    client order id so a duplicate is caught even if the venue would
    have accepted it. An id is recorded only when the order passes."""

    def __init__(self, limits: PreTradeLimits | None = None):
        self.limits = limits or PreTradeLimits()
        self.seen_ids: set[str] = set()

    def check(self, order: OrderRequest, mid_price: float | None) -> list[str]:
        """Return the list of rejection reasons; empty means approved."""
        reasons: list[str] = []
        if order.cl_ord_id in self.seen_ids:
            reasons.append(f"DUPLICATE_CL_ORD_ID {order.cl_ord_id}")
        if order.symbol in self.limits.restricted_symbols:
            reasons.append(f"RESTRICTED_SYMBOL {order.symbol}")
        if order.side not in ("BUY", "SELL"):
            reasons.append(f"INVALID_SIDE {order.side}")
        if order.quantity <= 0:
            reasons.append(f"NON_POSITIVE_QUANTITY {order.quantity}")
        elif order.quantity > self.limits.max_quantity:
            reasons.append(
                f"QUANTITY_OVER_LIMIT {order.quantity} > {self.limits.max_quantity}"
            )
        ref_price = order.price if order.price is not None else mid_price
        if order.price is not None and order.price <= 0:
            reasons.append(f"NON_POSITIVE_PRICE {order.price}")
        if ref_price is not None and order.quantity > 0:
            notional = ref_price * order.quantity
            if notional > self.limits.max_notional:
                reasons.append(
                    f"NOTIONAL_OVER_LIMIT {notional:,.0f} > "
                    f"{self.limits.max_notional:,.0f}"
                )
        if (
            order.price is not None
            and mid_price is not None
            and mid_price > 0
            and order.price > 0
        ):
            deviation_bps = abs(order.price - mid_price) / mid_price * 10_000
            if deviation_bps > self.limits.price_collar_bps:
                reasons.append(
                    f"PRICE_OUTSIDE_COLLAR {order.price} vs mid {mid_price} "
                    f"({deviation_bps:.1f} bps > {self.limits.price_collar_bps:.0f} bps)"
                )
        return reasons

    def approve(self, order: OrderRequest, mid_price: float | None) -> tuple[bool, list[str]]:
        """Check the order; on approval record its id and return
        (True, []). On rejection return (False, reasons) and do not
        record the id, so a corrected resubmission can use it."""
        reasons = self.check(order, mid_price)
        if reasons:
            return False, reasons
        self.seen_ids.add(order.cl_ord_id)
        return True, []
