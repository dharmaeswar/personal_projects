"""Credit research analytics: spread series, relative value, stress flags.

Works on synthetic, seeded spread histories only. A spread is quoted
in basis points over the risk-free curve. Nothing here is real market
data, a pricing model, or a recommendation.
"""

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SpreadPoint:
    """One daily credit-spread observation for an issuer or index."""

    symbol: str
    day: int  # 0-based index into the seeded history
    spread_bps: float


@dataclass
class CreditSpreadSeries:
    """A spread history for one issuer, with change statistics."""

    symbol: str
    sector: str
    points: list[SpreadPoint] = field(default_factory=list)

    def add(self, spread_bps: float) -> SpreadPoint:
        point = SpreadPoint(self.symbol, len(self.points), spread_bps)
        self.points.append(point)
        return point

    def spreads(self) -> list[float]:
        return [p.spread_bps for p in self.points]

    def latest(self) -> float:
        if not self.points:
            raise ValueError("no spread observations")
        return self.points[-1].spread_bps

    def change_bps(self) -> float:
        """Latest one-step spread change, in bps. 0.0 with < 2 points."""
        if len(self.points) < 2:
            return 0.0
        return self.points[-1].spread_bps - self.points[-2].spread_bps

    def mean_spread(self) -> float:
        values = self.spreads()
        return sum(values) / len(values) if values else 0.0

    def std_spread(self) -> float:
        values = self.spreads()
        if len(values) < 2:
            return 0.0
        mean = self.mean_spread()
        return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))

    def change_zscore(self) -> float:
        """Latest change expressed in units of the series' own spread
        volatility. 0.0 when there is no history to compare against."""
        changes = [
            self.points[i].spread_bps - self.points[i - 1].spread_bps
            for i in range(1, len(self.points))
        ]
        if len(changes) < 2:
            return 0.0
        mean = sum(changes) / len(changes)
        var = sum((c - mean) ** 2 for c in changes) / (len(changes) - 1)
        std = math.sqrt(var)
        if std == 0:
            return 0.0
        return (changes[-1] - mean) / std

    def is_widening(self, threshold_bps: float = 5.0) -> bool:
        return self.change_bps() >= threshold_bps

    def stress_flag(self, level_bps: float = 400.0, z_threshold: float = 2.0) -> bool:
        """Flagged when the spread itself is stressed, or the latest
        move is an outlier for this issuer."""
        return self.latest() >= level_bps or abs(self.change_zscore()) >= z_threshold


def sector_median(series_list: list[CreditSpreadSeries]) -> float:
    """Median latest spread across a list of series (0.0 if empty)."""
    values = sorted(s.latest() for s in series_list if s.points)
    if not values:
        return 0.0
    mid = len(values) // 2
    if len(values) % 2:
        return values[mid]
    return (values[mid - 1] + values[mid]) / 2.0


def relative_value(series: CreditSpreadSeries, peers: list[CreditSpreadSeries]) -> dict:
    """Issuer spread vs its sector peers.

    Returns the issuer spread, the peer median, the gap in bps, and a
    plain label: CHEAP (wider than peers), RICH (tighter than peers),
    or FAIR (within 10 bps of the peer median).
    """
    median = sector_median(peers)
    gap = series.latest() - median
    if gap > 10.0:
        label = "CHEAP"
    elif gap < -10.0:
        label = "RICH"
    else:
        label = "FAIR"
    return {
        "symbol": series.symbol,
        "spread_bps": series.latest(),
        "peer_median_bps": median,
        "gap_bps": round(gap, 2),
        "label": label,
    }


def seed_credit_universe() -> list[CreditSpreadSeries]:
    """Deterministic synthetic spread histories for a small credit desk
    universe. Values are invented for the demo, not market data."""
    histories = {
        # symbol: (sector, 10 daily spreads in bps)
        "IG-FIN-5Y": ("Financials", [98, 99, 101, 100, 102, 104, 103, 105, 107, 106]),
        "IG-FIN2-5Y": ("Financials", [105, 106, 104, 107, 108, 106, 109, 110, 108, 111]),
        "IG-IND-5Y": ("Industrials", [132, 130, 133, 135, 134, 138, 141, 140, 143, 145]),
        "IG-IND2-5Y": ("Industrials", [140, 142, 141, 144, 143, 146, 145, 147, 149, 148]),
        "HY-EN-5Y": ("Energy", [385, 392, 388, 401, 410, 398, 415, 422, 418, 430]),
        "HY-EN2-5Y": ("Energy", [370, 375, 372, 380, 385, 378, 390, 395, 392, 400]),
        "HY-RET-5Y": ("Retail", [445, 450, 448, 455, 462, 470, 465, 478, 485, 492]),
        "HY-RET2-5Y": ("Retail", [430, 435, 432, 440, 445, 438, 448, 455, 450, 460]),
        "IG-TECH-5Y": ("Technology", [88, 87, 89, 90, 88, 91, 92, 90, 93, 94]),
        "IG-TECH2-5Y": ("Technology", [95, 94, 96, 95, 97, 96, 98, 97, 99, 100]),
    }
    universe = []
    for symbol, (sector, spreads) in histories.items():
        series = CreditSpreadSeries(symbol, sector)
        for spread in spreads:
            series.add(float(spread))
        universe.append(series)
    return universe
