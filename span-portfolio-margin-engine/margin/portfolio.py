"""Synthetic portfolio, historical-simulation VaR and stress add-ons.

All market data is synthetic and seeded. No real prices, positions or
clearing-house data are used.
"""

from __future__ import annotations

import math
import random

from .reference import Position

# Intercommodity spread credits: (group A, group B, credit rate applied to
# the smaller of the two scanning risks). WTI/Brent are highly correlated
# crude benchmarks; WTI/NatGas only weakly so.
SPREAD_CREDITS = [
    ("WTI", "BRENT", 0.30),
    ("WTI", "NATGAS", 0.10),
]

STRESS_SCENARIOS = [
    ("price -20%, vol +50%", -0.20, 0.50),
    ("price +20%, vol +50%", 0.20, 0.50),
    ("price -10%, vol +100%", -0.10, 1.00),
    ("price -30%, vol unchanged", -0.30, 0.0),
]


def build_portfolio() -> list[Position]:
    """A synthetic cleared energy portfolio: WTI + Brent + NatGas."""
    return [
        # WTI crude: 10 long futures, 5 long ATM calls, 5 short OTM puts.
        Position("WTI", "CLF7", "FUT", 10, 75.00, 0, 0, 0.30, 0.04, 1000, 5.00, 0.10),
        Position("WTI", "CL 80C", "CALL", 5, 75.00, 80.00, 0.25, 0.30, 0.04, 1000, 5.00, 0.10),
        Position("WTI", "CL 70P", "PUT", -5, 75.00, 70.00, 0.25, 0.30, 0.04, 1000, 5.00, 0.10),
        # Brent crude: 8 short futures, 4 long ATM puts.
        Position("BRENT", "BRG7", "FUT", -8, 79.00, 0, 0, 0.28, 0.04, 1000, 5.00, 0.10),
        Position("BRENT", "BR 79P", "PUT", 4, 79.00, 79.00, 0.25, 0.28, 0.04, 1000, 5.00, 0.10),
        # NatGas: 20 long futures.
        Position("NATGAS", "NGF7", "FUT", 20, 3.20, 0, 0, 0.45, 0.04, 10000, 0.40, 0.15),
    ]


def portfolio_value(positions: list[Position]) -> float:
    """Current mark-to-market value of the portfolio (options at BS value)."""
    from .reference import bs_price

    return sum(p.qty * p.mult * bs_price(p, p.under, p.vol) for p in positions)


def historical_var(
    positions: list[Position], days: int = 1000, confidence: float = 0.99, seed: int = 7
) -> float:
    """1-day historical-simulation VaR from seeded synthetic daily returns.

    Each group gets its own seeded normal daily return series (vols taken
    from the positions' implied vols, scaled to a day). Portfolio P&L per
    day is the delta approximation: sum over positions of qty * mult *
    underlying price * group return (options use their delta via a bumped
    revaluation for accuracy).
    """
    from .reference import bs_price

    rng = random.Random(seed)
    groups = sorted({p.group for p in positions})
    # Daily vol per group: annual vol / sqrt(252), from the first position.
    daily_vol = {}
    for g in groups:
        p0 = next(p for p in positions if p.group == g)
        daily_vol[g] = p0.vol / math.sqrt(252)
    # Correlated-ish returns: WTI/BRENT share a common crude shock.
    losses = []
    base_value = portfolio_value(positions)
    for _ in range(days):
        crude = rng.gauss(0, 1)
        rets = {}
        for g in groups:
            shock = crude if g in ("WTI", "BRENT") else rng.gauss(0, 1)
            idio = rng.gauss(0, 1)
            rets[g] = daily_vol[g] * (0.8 * shock + 0.6 * idio)
        value = 0.0
        for p in positions:
            new_under = p.under * (1 + rets[p.group])
            new_vol = max(p.vol * (1 + 0.1 * rng.gauss(0, 1)), 0.01)
            value += p.qty * p.mult * bs_price(p, new_under, new_vol)
        losses.append(base_value - value)
    losses.sort()
    idx = min(int(math.ceil(confidence * days)) - 1, days - 1)
    return losses[idx]


def stress_losses(positions: list[Position]) -> dict[str, float]:
    """Loss under each stress scenario (full revaluation, floor at 0)."""
    from .reference import bs_price

    base = portfolio_value(positions)
    out = {}
    for name, price_shock, vol_shock in STRESS_SCENARIOS:
        value = 0.0
        for p in positions:
            new_under = p.under * (1 + price_shock)
            new_vol = max(p.vol * (1 + vol_shock), 0.01)
            value += p.qty * p.mult * bs_price(p, new_under, new_vol)
        out[name] = max(base - value, 0.0)
    return out


def intercommodity_credit(group_risks: dict[str, float]) -> float:
    credit = 0.0
    for a, b, rate in SPREAD_CREDITS:
        if a in group_risks and b in group_risks:
            credit += rate * min(group_risks[a], group_risks[b])
    return credit
