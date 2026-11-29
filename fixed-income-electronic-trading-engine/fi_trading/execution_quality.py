"""Execution-quality monitoring and algo selection.

Tracks fills against the arrival mid, flags slippage breaches for the
operations desk, and scores simple algos (TWAP / VWAP / LIMIT) by
realised slippage so the router can pick the best one for the next
slice. Slippage is signed so a positive number is always worse for
the trader: a buy above the mid and a sell below the mid both cost
money.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class QualityFill:
    symbol: str
    side: str  # "BUY" or "SELL"
    price: float
    quantity: int
    arrival_mid: float
    algo: str  # e.g. "TWAP", "VWAP", "LIMIT"


class ExecutionQuality:
    """Fill-level slippage, breach alerts and per-algo ranking."""

    def __init__(self, alert_threshold_bps: float = 10.0):
        self.alert_threshold_bps = alert_threshold_bps
        self.fills: list[QualityFill] = []

    @staticmethod
    def slippage_bps(fill: QualityFill) -> float:
        """Signed slippage in basis points; positive is always worse."""
        if fill.arrival_mid == 0:
            return 0.0
        raw = (fill.price - fill.arrival_mid) / fill.arrival_mid * 10_000
        return raw if fill.side == "BUY" else -raw

    def add_fill(self, fill: QualityFill) -> dict | None:
        """Record a fill. Returns an alert dict when the fill breaches
        the threshold, otherwise None."""
        self.fills.append(fill)
        slippage = self.slippage_bps(fill)
        if slippage > self.alert_threshold_bps:
            return {
                "type": "SLIPPAGE_BREACH",
                "symbol": fill.symbol,
                "side": fill.side,
                "algo": fill.algo,
                "slippage_bps": round(slippage, 2),
                "threshold_bps": self.alert_threshold_bps,
            }
        return None

    def _selected(self, symbol: str | None, algo: str | None) -> list[QualityFill]:
        return [
            f
            for f in self.fills
            if (symbol is None or f.symbol == symbol)
            and (algo is None or f.algo == algo)
        ]

    def average_slippage_bps(
        self, symbol: str | None = None, algo: str | None = None
    ) -> float:
        fills = self._selected(symbol, algo)
        if not fills:
            return 0.0
        return sum(self.slippage_bps(f) for f in fills) / len(fills)

    def fill_rate(self, ordered_qty: int, filled_qty: int) -> float:
        """Share of ordered quantity that filled, 0..1."""
        if ordered_qty <= 0:
            return 0.0
        return min(1.0, filled_qty / ordered_qty)

    def algo_ranking(self) -> list[tuple[str, float, int]]:
        """(algo, average slippage bps, fill count), best first."""
        algos = sorted({f.algo for f in self.fills})
        ranked = [
            (algo, self.average_slippage_bps(algo=algo),
             len(self._selected(None, algo)))
            for algo in algos
        ]
        return sorted(ranked, key=lambda row: row[1])

    def best_algo(self) -> str | None:
        ranked = self.algo_ranking()
        return ranked[0][0] if ranked else None

    def alerts(self) -> list[dict]:
        """Every recorded fill that breached the threshold."""
        return [
            {
                "type": "SLIPPAGE_BREACH",
                "symbol": f.symbol,
                "side": f.side,
                "algo": f.algo,
                "slippage_bps": round(self.slippage_bps(f), 2),
                "threshold_bps": self.alert_threshold_bps,
            }
            for f in self.fills
            if self.slippage_bps(f) > self.alert_threshold_bps
        ]

    def summary(self) -> dict:
        return {
            "fills": len(self.fills),
            "avg_slippage_bps": round(self.average_slippage_bps(), 3),
            "breaches": len(self.alerts()),
            "best_algo": self.best_algo(),
        }
