"""Pre-trade risk checks for retail equity orders.

Every order passes through these checks before it reaches the router:
notional and quantity limits, fat-finger price checks against a reference
price, per-symbol position limits, and a kill switch that halts all routing.
"""

from dataclasses import dataclass, field


@dataclass
class Order:
    """A parent retail order, before routing."""

    order_id: str
    symbol: str
    side: str  # "BUY" or "SELL"
    quantity: int
    limit_price: float | None = None  # None = market order
    order_type: str = "LIMIT"  # LIMIT, MARKET, IOC
    account: str = "RETAIL-001"


@dataclass
class RiskCheck:
    """One check result: pass, or the reason the order was rejected."""

    name: str
    passed: bool
    detail: str = ""


@dataclass
class RiskLimits:
    """Configurable limits; values are parameters, not market facts."""

    max_order_notional: float = 250_000.0
    max_order_quantity: int = 10_000
    max_position_shares: int = 50_000
    fat_finger_bps: float = 500.0  # 5% away from reference price
    max_daily_notional: float = 5_000_000.0


@dataclass
class RiskEngine:
    """Stateful pre-trade risk engine."""

    limits: RiskLimits = field(default_factory=RiskLimits)
    positions: dict = field(default_factory=dict)  # symbol -> signed shares
    daily_notional: float = 0.0
    kill_switch: bool = False

    def check(self, order: Order, reference_price: float) -> list:
        """Run every check; an empty reject list means the order may route."""
        results = []
        if self.kill_switch:
            results.append(RiskCheck("kill_switch", False, "kill switch is ON"))
            return results
        if order.side not in ("BUY", "SELL"):
            results.append(RiskCheck("side", False, f"unknown side {order.side!r}"))
        if order.quantity <= 0:
            results.append(RiskCheck("quantity", False, "quantity must be positive"))
        elif order.quantity > self.limits.max_order_quantity:
            results.append(
                RiskCheck(
                    "quantity",
                    False,
                    f"{order.quantity} exceeds max {self.limits.max_order_quantity}",
                )
            )
        notional = order.quantity * reference_price
        if notional > self.limits.max_order_notional:
            results.append(
                RiskCheck(
                    "notional",
                    False,
                    f"${notional:,.0f} exceeds max ${self.limits.max_order_notional:,.0f}",
                )
            )
        if self.daily_notional + notional > self.limits.max_daily_notional:
            results.append(
                RiskCheck("daily_notional", False, "would breach daily notional cap")
            )
        if order.limit_price is not None and reference_price > 0:
            drift_bps = abs(order.limit_price - reference_price) / reference_price * 10_000
            if drift_bps > self.limits.fat_finger_bps:
                results.append(
                    RiskCheck(
                        "fat_finger",
                        False,
                        f"limit {order.limit_price} is {drift_bps:.0f} bps from reference {reference_price}",
                    )
                )
        signed = order.quantity if order.side == "BUY" else -order.quantity
        new_position = self.positions.get(order.symbol, 0) + signed
        if abs(new_position) > self.limits.max_position_shares:
            results.append(
                RiskCheck(
                    "position",
                    False,
                    f"position would reach {new_position} shares, max {self.limits.max_position_shares}",
                )
            )
        if not results:
            results.append(RiskCheck("all", True, "all pre-trade checks passed"))
        return results

    def record_fill(self, order: Order, fill_price: float, fill_qty: int) -> None:
        """Book a fill into positions and daily notional after routing."""
        signed = fill_qty if order.side == "BUY" else -fill_qty
        self.positions[order.symbol] = self.positions.get(order.symbol, 0) + signed
        self.daily_notional += fill_qty * fill_price

    def halt(self) -> None:
        self.kill_switch = True

    def resume(self) -> None:
        self.kill_switch = False
