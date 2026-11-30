"""Historical VaR / expected shortfall and a stress-loss capital summary.

VaR uses a seeded one-year series of daily portfolio returns.  The daily
P&L volatility is derived from the portfolio DV01 and an assumed daily
yield-move volatility (6bp), so the risk numbers stay tied to the book's
own rate sensitivity instead of an invented return series.  The capital
summary is an internal stress-loss view: the requirement is the worst
scenario loss plus the credit-spread stress loss, with a concentration
add-on for any sector above 40% of market value.  It is labelled as an
internal view, not a regulatory filing calculation.
"""

from __future__ import annotations

import random


def daily_pnl_volatility(portfolio, curve, daily_yield_vol_bp=6.0):
    """Daily P&L standard deviation from DV01 and yield volatility."""
    return portfolio.aggregate_dv01(curve) * daily_yield_vol_bp


def historical_var(portfolio, curve, days=250, seed=20261130,
                   daily_yield_vol_bp=6.0):
    """95% / 99% VaR and expected shortfall over the seeded return series.

    Returns losses as positive dollar amounts.
    """
    rng = random.Random(seed)
    mv = portfolio.market_value(curve)
    sigma = daily_pnl_volatility(portfolio, curve, daily_yield_vol_bp)
    losses = sorted(-rng.gauss(0.0, sigma) for _ in range(days))

    def var_at(level):
        idx = int(level * days) - 1
        return max(losses[idx], 0.0)

    def expected_shortfall(level):
        idx = int(level * days) - 1
        tail = losses[idx:]
        return max(sum(tail) / len(tail), 0.0)

    return {
        "var_95": var_at(0.95),
        "var_99": var_at(0.99),
        "es_95": expected_shortfall(0.95),
        "es_99": expected_shortfall(0.99),
        "var_95_pct": var_at(0.95) / mv,
        "var_99_pct": var_at(0.99) / mv,
    }


def capital_summary(portfolio, curve, scenario_results,
                    capital_held=None):
    """Stress-loss capital requirement from the scenario set.

    Requirement = worst rate-scenario loss + credit-spread stress loss
    + concentration add-on (10% of any sector above 40% of market value).
    ``capital_held`` defaults to 5% of market value when not given.
    """
    mv = portfolio.market_value(curve)
    worst_rate = min(
        (r for r in scenario_results if "spreads" not in r["name"]),
        key=lambda r: r["pnl"])
    spread_stress = min(
        (r for r in scenario_results if "spreads" in r["name"]),
        key=lambda r: r["pnl"])
    worst_loss = max(-worst_rate["pnl"], 0.0)
    spread_loss = max(-spread_stress["pnl"], 0.0)
    concentration = 0.0
    for sector, entry in portfolio.sector_breakdown(curve).items():
        if entry["weight"] > 0.40:
            concentration += 0.10 * entry["market_value"]
    requirement = worst_loss + spread_loss + concentration
    held = capital_held if capital_held is not None else 0.05 * mv
    return {
        "market_value": mv,
        "worst_rate_scenario": worst_rate["name"],
        "worst_rate_loss": worst_loss,
        "spread_stress_scenario": spread_stress["name"],
        "spread_stress_loss": spread_loss,
        "concentration_addon": concentration,
        "requirement": requirement,
        "capital_held": held,
        "coverage_ratio": held / requirement if requirement else float("inf"),
    }
