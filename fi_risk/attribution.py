"""Risk-driver attribution and backtesting for a fixed-income portfolio.

Two analyses a desk quant runs for portfolio managers:

1. **Risk-driver attribution** — split the book's DV01 into a rate driver
   (key-rate buckets) and a spread driver (per-sector spread DV01), so a PM
   can see whether a position is a rates bet or a credit bet.
2. **Scenario P&L decomposition** — for a combined scenario (rates move
   plus spread move), reprice with the rate move only, the spread move
   only, and both together, and report the interaction term so the sum
   reconciles exactly to the reported scenario P&L.
3. **DV01 backtest** — replay seeded daily parallel yield moves, compare
   the DV01-predicted 1-day P&L with the P&L from full repricing, and
   report the prediction error.  A DV01 view that cannot predict its own
   repriced P&L is not a view a PM should trust.

All market data is synthetic and seeded; nothing here is a real market
move or a real portfolio.
"""

from __future__ import annotations

import random


def _reprice(portfolio, curve, spread_shifts=None, prepay_factor=1.0):
    """Portfolio market value under a curve and per-sector spread shifts."""
    spread_shifts = spread_shifts or {}
    total = 0.0
    for bond in portfolio.bonds:
        spread = bond.spread_bp + spread_shifts.get(bond.sector, 0.0)
        mat = bond.maturity_years
        if bond.sector == "Agency MBS" and prepay_factor != 1.0:
            mat = bond.maturity_years * prepay_factor
        total += bond.price(curve, spread_bp=spread,
                            maturity_years=mat) / 100.0 * bond.face
    return total


def decompose_scenario_pnl(portfolio, curve, scenario_spec):
    """Split one scenario's P&L into rate, spread and interaction parts.

    ``scenario_spec`` uses the same keys as the SCENARIOS table in
    ``scenarios.py`` (``curve_shift``, ``spread_shifts``,
    ``mbs_prepay_factor``).  The prepayment effect is grouped with the
    spread leg, since it reprices the MBS sector rather than the curve.
    Returns a dict whose rate + spread + interaction parts sum exactly
    (up to floating-point rounding) to the scenario's total P&L.
    """
    base_mv = portfolio.market_value(curve)
    shifted = curve
    if "curve_shift" in scenario_spec:
        shifted = curve.shifted(bps=scenario_spec["curve_shift"][0],
                                shape=scenario_spec["curve_shift"][1])
    spread_shifts = scenario_spec.get("spread_shifts", {})
    prepay = scenario_spec.get("mbs_prepay_factor", 1.0)
    rate_mv = _reprice(portfolio, shifted)
    spread_mv = _reprice(portfolio, curve, spread_shifts, prepay)
    total_mv = _reprice(portfolio, shifted, spread_shifts, prepay)
    rate_pnl = rate_mv - base_mv
    spread_pnl = spread_mv - base_mv
    total_pnl = total_mv - base_mv
    return {
        "rate_pnl": rate_pnl,
        "spread_pnl": spread_pnl,
        "interaction_pnl": total_pnl - rate_pnl - spread_pnl,
        "total_pnl": total_pnl,
        "market_value": total_mv,
    }


def risk_driver_attribution(portfolio, curve):
    """DV01 split by rate driver (key-rate buckets) and spread driver.

    Rate DV01 per bucket comes from bumping one tenor bucket 1bp and
    repricing; spread DV01 per sector comes from widening that sector's
    spread 1bp and repricing.  The two legs sum to the book's total
    rate-plus-spread sensitivity, so a PM sees which driver dominates.
    """
    mv = portfolio.market_value(curve)
    buckets = portfolio.key_rate_durations(curve)
    rate_dv01 = {bucket: duration * mv / 10000.0
                 for bucket, duration in buckets.items()}
    spread_dv01 = {}
    for sector in sorted({b.sector for b in portfolio.bonds}):
        bumped = _reprice(portfolio, curve, {sector: 1.0})
        spread_dv01[sector] = mv - bumped
    return {
        "market_value": mv,
        "rate_dv01_by_bucket": rate_dv01,
        "total_rate_dv01": sum(rate_dv01.values()),
        "spread_dv01_by_sector": spread_dv01,
        "total_spread_dv01": sum(spread_dv01.values()),
    }


def backtest_dv01(portfolio, curve, days=60, seed=20261206,
                  daily_yield_vol_bp=6.0):
    """Backtest the DV01 view against full repricing over seeded days.

    Each day draws a parallel yield move from a seeded normal
    distribution, reprices the whole book, and compares the realised P&L
    with the DV01 prediction (``-DV01 * move_bp``).  Returns the mean
    absolute error, the worst-day error, the share of days where the
    prediction got the sign right, and the worst realised daily loss.
    """
    rng = random.Random(seed)
    dv01 = portfolio.aggregate_dv01(curve)
    errors = []
    correct_sign = 0
    worst_loss = 0.0
    for _ in range(days):
        move_bp = rng.gauss(0.0, daily_yield_vol_bp)
        shifted = curve.shifted(bps=move_bp)
        realised = _reprice(portfolio, shifted) - portfolio.market_value(curve)
        predicted = -dv01 * move_bp
        errors.append(abs(realised - predicted))
        if (realised >= 0) == (predicted >= 0):
            correct_sign += 1
        worst_loss = min(worst_loss, realised)
    return {
        "days": days,
        "mean_abs_error": sum(errors) / len(errors),
        "max_abs_error": max(errors),
        "sign_accuracy": correct_sign / days,
        "worst_daily_loss": worst_loss,
    }
