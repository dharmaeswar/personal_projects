"""Trading limits: per-order notional cap, per-account daily notional cap,
and per-symbol position cap. The checker is pure: it takes the order and
the account's current state and returns (ok, reason).
"""

from dataclasses import dataclass


@dataclass
class Limits:
    max_order_notional: float = 50_000.0
    max_daily_notional: float = 200_000.0
    max_position_qty: int = 5_000


class LimitChecker:
    def __init__(self, limits=None):
        self.limits = limits or Limits()
        self.daily_notional = {}  # account_id -> notional used today

    def check(self, order, position_qty):
        """Return (ok, reason). reason is "" when ok."""
        if order.notional > self.limits.max_order_notional:
            return False, (
                f"order notional ${order.notional:,.2f} exceeds per-order "
                f"cap ${self.limits.max_order_notional:,.2f}"
            )
        used = self.daily_notional.get(order.account_id, 0.0)
        if used + order.notional > self.limits.max_daily_notional:
            return False, (
                f"daily notional ${used + order.notional:,.2f} would exceed "
                f"cap ${self.limits.max_daily_notional:,.2f}"
            )
        new_position = position_qty + order.qty if order.side == "BUY" else position_qty - order.qty
        if order.side == "BUY" and new_position > self.limits.max_position_qty:
            return False, (
                f"position {new_position} shares of {order.symbol} would "
                f"exceed cap {self.limits.max_position_qty}"
            )
        return True, ""

    def record(self, order):
        self.daily_notional[order.account_id] = round(
            self.daily_notional.get(order.account_id, 0.0) + order.notional, 2
        )
