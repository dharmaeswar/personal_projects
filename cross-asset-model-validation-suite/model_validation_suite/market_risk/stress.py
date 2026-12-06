"""Stress testing and scenario analysis for a cross-asset book.

Each scenario is a named set of factor shocks — a rate move in basis
points, an equity move in percent, an FX move in percent, a volatility
move in points. ``apply_scenario`` runs a scenario through the
portfolio's linear sensitivities and returns the total P&L impact and
the per-asset-class split, so the worst scenario is visible at a glance.
"""

from __future__ import annotations

# Shocks are (rate_bp, equity_pct, fx_pct, vol_pts).
STRESS_SCENARIOS = {
    "rates_up_100bp": (100.0, 0.0, 0.0, 0.0),
    "rates_down_100bp": (-100.0, 0.0, 0.0, 0.0),
    "equity_selloff_20pct": (0.0, -20.0, 0.0, 0.0),
    "fx_move_10pct": (0.0, 0.0, -10.0, 0.0),
    "vol_spike_10pts": (0.0, 0.0, 0.0, 10.0),
    "combined_shock": (100.0, -20.0, -10.0, 10.0),
    "stagflation_shock": (150.0, -15.0, -5.0, 8.0),
}


def apply_scenario(portfolio, scenario_name):
    """Run one named scenario; returns total and per-class P&L."""
    if scenario_name not in STRESS_SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario_name!r}")
    rate_bp, equity_pct, fx_pct, vol_pts = STRESS_SCENARIOS[scenario_name]
    by_class = {}
    for p in portfolio.positions:
        pnl = p.pnl_for_shocks(rate_bp, equity_pct, fx_pct, vol_pts)
        by_class[p.asset_class] = by_class.get(p.asset_class, 0.0) + pnl
    return {
        "scenario": scenario_name,
        "shocks": {
            "rate_bp": rate_bp,
            "equity_pct": equity_pct,
            "fx_pct": fx_pct,
            "vol_pts": vol_pts,
        },
        "total_pnl": sum(by_class.values()),
        "pnl_by_asset_class": by_class,
    }


def run_all_scenarios(portfolio):
    """Run every named scenario; worst (most negative) first."""
    results = [apply_scenario(portfolio, name) for name in STRESS_SCENARIOS]
    results.sort(key=lambda r: r["total_pnl"])
    return results


def worst_scenario(portfolio):
    """The single scenario with the largest portfolio loss."""
    return run_all_scenarios(portfolio)[0]
