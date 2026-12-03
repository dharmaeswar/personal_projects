"""Independent Python reference for the C++ margin engine.

Mirrors src/margin_engine.cpp exactly (same scenario grid, same
Black-Scholes, same short-option-minimum rule) so the run can cross-check
the compiled engine against an independent implementation. Any disagreement
beyond 1e-6 relative is a bug in one of the two.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# (price fraction of scanning range, vol direction), scenarios 1..16.
SCENARIOS = [
    (0.0, 0.0), (0.0, 1.0), (0.0, -1.0),
    (1 / 3, 1.0), (1 / 3, -1.0), (-1 / 3, 1.0), (-1 / 3, -1.0),
    (2 / 3, 1.0), (2 / 3, -1.0), (-2 / 3, 1.0), (-2 / 3, -1.0),
    (1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0), (1.0, 0.0),
]


@dataclass
class Position:
    group: str
    symbol: str
    kind: str  # FUT, CALL, PUT
    qty: float
    under: float
    strike: float
    expiry: float  # years
    vol: float
    rate: float
    mult: float
    scan: float  # scanning range, price units
    vol_shift: float

    def to_tsv(self) -> str:
        return "\t".join([
            self.group, self.symbol, self.kind,
            str(self.qty), str(self.under), str(self.strike),
            str(self.expiry), str(self.vol), str(self.rate),
            str(self.mult), str(self.scan), str(self.vol_shift),
        ])


def norm_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def bs_price(p: Position, s: float, sigma: float) -> float:
    if p.kind == "FUT":
        return s
    if p.expiry <= 0 or sigma <= 0:
        if p.kind == "CALL":
            return max(s - p.strike, 0.0)
        return max(p.strike - s, 0.0)
    d1 = (math.log(s / p.strike) + (p.rate + 0.5 * sigma * sigma) * p.expiry) / (
        sigma * math.sqrt(p.expiry)
    )
    d2 = d1 - sigma * math.sqrt(p.expiry)
    disc = math.exp(-p.rate * p.expiry)
    if p.kind == "CALL":
        return s * norm_cdf(d1) - p.strike * disc * norm_cdf(d2)
    return p.strike * disc * norm_cdf(-d2) - s * norm_cdf(-d1)


def position_pnl(p: Position, scenario: int) -> float:
    """scenario is 0-based; P&L of one position under that scenario."""
    frac, vdir = SCENARIOS[scenario]
    new_price = p.under + frac * p.scan
    new_vol = max(p.vol + vdir * p.vol_shift, 0.01)
    return p.qty * p.mult * (bs_price(p, new_price, new_vol) - bs_price(p, p.under, p.vol))


def group_scanning_risk(positions: list[Position]) -> tuple[float, int, dict[int, float]]:
    """Return (scanning risk, worst scenario 1-based, scenario P&L map)."""
    pnls = {}
    for s in range(16):
        pnls[s + 1] = sum(position_pnl(p, s) for p in positions)
    worst = min(pnls, key=lambda k: pnls[k])
    return max(-pnls[worst], 0.0), worst, pnls


def short_option_minimum(positions: list[Position]) -> float:
    som = 0.0
    for p in positions:
        if p.kind in ("CALL", "PUT") and p.qty < 0:
            som += (-p.qty) * p.mult * 0.25 * p.scan
    return som


def group_margin(positions: list[Position]) -> dict:
    risk, worst, pnls = group_scanning_risk(positions)
    som = short_option_minimum(positions)
    return {
        "scanning_risk": risk,
        "worst_scenario": worst,
        "short_option_minimum": som,
        "scenario_pnl": pnls,
    }
