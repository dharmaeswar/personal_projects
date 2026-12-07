"""VaR, P&L explain and scenario analysis for the cross-asset book.

Built for the Millennium Quant Risk Researcher role (REQ-31941): the JD's
work is monitoring and explaining P&L, performance and risk for
quantitative-strategy portfolios, building performance-attribution and
risk analytics, and developing simulation models for risk measurement
(VaR enhancements, scenario analysis, factor modelling).

All inputs are synthetic and seeded. The factor returns are simulated
from a one-factor correlation model; the trade sensitivities below are
labelled illustrative delta proxies, not calibrated market betas, and
the VaR is a historical simulation on those simulated returns — the
point is the analytics workflow (attribution, backtest, scenarios),
not a production risk number.
"""

from __future__ import annotations

import math
import random
import statistics

from capital.trades import Trade, build_book

FACTOR_VOLS = {
    "rates": 0.004,
    "fx": 0.005,
    "equity": 0.010,
    "credit": 0.006,
    "commodity": 0.015,
}

# Illustrative delta proxies by instrument (labelled simplification:
# real deltas come from pricing models, not from instrument type).
SENSITIVITY = {
    "swap": 0.08,
    "forward": 1.0,
    "option": 0.5,
    "cds": 0.8,
    "future": 1.0,
}

# Scenario shocks, as factor returns (e.g. rates +100bp ~= +1% factor move).
SCENARIOS = {
    "Rates +100bp": {"rates": 0.010},
    "Equities -10%": {"equity": -0.10},
    "Credit spreads +200bp": {"credit": -0.020},
    "Commodities -15%": {"commodity": -0.15},
    "USD +5% (FX)": {"fx": 0.05},
    "Combined stress": {"rates": 0.010, "equity": -0.10, "credit": -0.020,
                        "commodity": -0.15, "fx": 0.05},
}


def simulate_factor_returns(n_days: int = 252, seed: int = 11,
                            rho: float = 0.3) -> list[dict[str, float]]:
    """Seeded daily factor returns: one common factor + idiosyncratic."""
    rng = random.Random(seed)
    common_scale = math.sqrt(rho)
    idio_scale = math.sqrt(1.0 - rho)
    days: list[dict[str, float]] = []
    for _ in range(n_days):
        common = rng.gauss(0.0, 1.0)
        day = {}
        for factor, vol in FACTOR_VOLS.items():
            day[factor] = vol * (common_scale * common
                                 + idio_scale * rng.gauss(0.0, 1.0))
        days.append(day)
    return days


def trade_daily_pnl(trade: Trade, factor_return: float,
                    idio_shock: float = 0.0) -> float:
    """One day's P&L for one trade: factor move + carry + idiosyncratic."""
    sens = SENSITIVITY.get(trade.instrument, 0.5)
    factor_pnl = trade.notional * sens * factor_return
    carry = trade.expected_pnl / 252.0
    idio = trade.notional * 0.001 * idio_shock
    return factor_pnl + carry + idio


def book_pnl_series(book: list[Trade], n_days: int = 252,
                    seed: int = 11) -> list[float]:
    """Daily book P&L over the simulated factor history."""
    factor_days = simulate_factor_returns(n_days, seed)
    rng = random.Random(seed + 1)
    series: list[float] = []
    for day in factor_days:
        total = 0.0
        for trade in book:
            total += trade_daily_pnl(trade, day[trade.asset_class],
                                     rng.gauss(0.0, 1.0))
        series.append(total)
    return series


def historical_var(pnl: list[float], confidence: float = 0.95) -> float:
    """Historical VaR as a positive loss number (worst (1-c) quantile)."""
    if not pnl:
        raise ValueError("empty P&L series")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must be between 0 and 1")
    losses = sorted(-x for x in pnl)
    # 95th percentile of losses: the (1 - confidence) tail from the top.
    index = math.ceil(confidence * len(losses)) - 1
    return losses[max(0, index)]


def expected_shortfall(pnl: list[float], confidence: float = 0.95) -> float:
    """Mean loss beyond the VaR threshold (positive loss number)."""
    var = historical_var(pnl, confidence)
    tail = [loss for loss in (-x for x in pnl) if loss >= var - 1e-9]
    if not tail:
        return var
    return sum(tail) / len(tail)


def pnl_explain(book: list[Trade], factor_day: dict[str, float],
                seed: int = 5) -> dict:
    """Decompose one day's book P&L into carry, per-factor and residual.

    Returns carry, a per-factor P&L map, the idiosyncratic residual and
    the total; the parts sum to the total by construction, which the
    tests check.
    """
    rng = random.Random(seed)
    carry = sum(t.expected_pnl for t in book) / 252.0
    factors: dict[str, float] = {f: 0.0 for f in FACTOR_VOLS}
    residual = 0.0
    for trade in book:
        sens = SENSITIVITY.get(trade.instrument, 0.5)
        factors[trade.asset_class] += trade.notional * sens * factor_day[trade.asset_class]
        residual += trade.notional * 0.001 * rng.gauss(0.0, 1.0)
    total = carry + sum(factors.values()) + residual
    return {"carry": carry, "factors": factors, "residual": residual,
            "total": total}


def factor_attribution(book: list[Trade], n_days: int = 252,
                       seed: int = 11) -> dict[str, float]:
    """Share of total absolute daily P&L explained by each factor."""
    factor_days = simulate_factor_returns(n_days, seed)
    totals: dict[str, float] = {f: 0.0 for f in FACTOR_VOLS}
    for day in factor_days:
        for trade in book:
            sens = SENSITIVITY.get(trade.instrument, 0.5)
            totals[trade.asset_class] += abs(trade.notional * sens
                                              * day[trade.asset_class])
    grand = sum(totals.values())
    if grand == 0:
        return {f: 0.0 for f in FACTOR_VOLS}
    return {f: v / grand for f, v in totals.items()}


def scenario_pnl(book: list[Trade], shocks: dict[str, float]) -> float:
    """Book P&L under a named scenario shock (factor returns)."""
    total = 0.0
    for trade in book:
        shock = shocks.get(trade.asset_class, 0.0)
        sens = SENSITIVITY.get(trade.instrument, 0.5)
        total += trade.notional * sens * shock
    return total


def run_scenarios(book: list[Trade]) -> dict[str, float]:
    """P&L for every scenario in SCENARIOS."""
    return {name: scenario_pnl(book, shocks)
            for name, shocks in SCENARIOS.items()}


def backtest_var(pnl: list[float], confidence: float = 0.95) -> dict:
    """Breach count of a rolling historical VaR (60-day window).

    Uses each day's VaR estimated from the prior 60 days and counts
    how often the next day's loss exceeds it. A well-calibrated 95%
    VaR should breach about 5% of the time.
    """
    window = 60
    breaches = 0
    tested = 0
    for i in range(window, len(pnl)):
        var = historical_var(pnl[i - window:i], confidence)
        tested += 1
        if -pnl[i] > var:
            breaches += 1
    return {"tested": tested, "breaches": breaches,
            "breach_rate": breaches / tested if tested else 0.0,
            "expected_rate": 1.0 - confidence}


def risk_summary(book: list[Trade] | None = None) -> dict:
    """One-call summary: VaR/ES, attribution, scenarios, backtest."""
    book = build_book() if book is None else book
    pnl = book_pnl_series(book)
    return {
        "days": len(pnl),
        "mean_daily_pnl": statistics.fmean(pnl),
        "std_daily_pnl": statistics.pstdev(pnl),
        "var_95": historical_var(pnl, 0.95),
        "var_99": historical_var(pnl, 0.99),
        "es_95": expected_shortfall(pnl, 0.95),
        "es_99": expected_shortfall(pnl, 0.99),
        "factor_attribution": factor_attribution(book),
        "scenarios": run_scenarios(book),
        "backtest_95": backtest_var(pnl, 0.95),
    }
