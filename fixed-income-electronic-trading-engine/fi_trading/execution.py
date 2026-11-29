"""Execution analytics: effective spread, VWAP slippage, fill rate."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Fill:
    symbol: str
    side: str  # "BUY" or "SELL"
    price: float
    quantity: int
    mid_at_order: float  # mid price when the order was placed
    vwap_benchmark: float  # session VWAP for the symbol


class ExecutionAnalytics:
    """Best-execution metrics computed from fills.

    Effective spread (bps) = 2 * |fill price - mid| / mid * 10,000.
    VWAP slippage (bps) = (fill - VWAP) / VWAP * 10,000, signed so a
    positive number is always worse for the trader.
    """

    def __init__(self):
        self.fills: list[Fill] = []

    def add_fill(self, fill: Fill) -> None:
        self.fills.append(fill)

    @staticmethod
    def effective_spread_bps(fill: Fill) -> float:
        if fill.mid_at_order == 0:
            return 0.0
        return 2.0 * abs(fill.price - fill.mid_at_order) / fill.mid_at_order * 10_000

    @staticmethod
    def vwap_slippage_bps(fill: Fill) -> float:
        if fill.vwap_benchmark == 0:
            return 0.0
        raw = (fill.price - fill.vwap_benchmark) / fill.vwap_benchmark * 10_000
        return raw if fill.side == "BUY" else -raw

    def average_effective_spread_bps(self, symbol: str | None = None) -> float:
        fills = [f for f in self.fills if symbol is None or f.symbol == symbol]
        if not fills:
            return 0.0
        return sum(self.effective_spread_bps(f) for f in fills) / len(fills)

    def average_vwap_slippage_bps(self, symbol: str | None = None) -> float:
        fills = [f for f in self.fills if symbol is None or f.symbol == symbol]
        if not fills:
            return 0.0
        return sum(self.vwap_slippage_bps(f) for f in fills) / len(fills)

    def fill_rate(self, ordered_qty: int, filled_qty: int) -> float:
        """Share of ordered quantity that filled, 0..1."""
        if ordered_qty <= 0:
            return 0.0
        return min(1.0, filled_qty / ordered_qty)

    def summary(self) -> dict:
        return {
            "fills": len(self.fills),
            "avg_effective_spread_bps": round(self.average_effective_spread_bps(), 3),
            "avg_vwap_slippage_bps": round(self.average_vwap_slippage_bps(), 3),
        }
