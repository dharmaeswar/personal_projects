"""Product health KPIs for multi-asset strategies.

Pure functions over the seeded strategy rows: excess return vs
benchmark, flow rate, organic growth, risk-adjusted return, and a
composite product-health score used on the executive scorecard.
"""

from __future__ import annotations

RISK_FREE_RATE_PCT = 4.0


def excess_return(ret_pct, bench_pct):
    """Return minus benchmark, in percentage points."""
    return round(ret_pct - bench_pct, 2)


def flow_rate_pct(net_flow_usd_m, aum_usd_m):
    """Net flows as a share of AUM, in percent."""
    if aum_usd_m == 0:
        return 0.0
    return round(100.0 * net_flow_usd_m / aum_usd_m, 2)


def sharpe_like(ret_3y_pct, volatility_pct, risk_free=RISK_FREE_RATE_PCT):
    """(3y return - risk-free rate) / volatility; None when vol is 0."""
    if volatility_pct == 0:
        return None
    return round((ret_3y_pct - risk_free) / volatility_pct, 2)


def health_score(strategy):
    """Composite 0-100 product-health score.

    Weights: 3y excess return 40, flow rate 30, risk-adjusted return 30.
    Each component is clipped to [0, 100] before weighting so one
    extreme cannot dominate the score.
    """
    exc = excess_return(strategy["ret_3y"], strategy["bench_3y"])
    exc_pts = min(max((exc + 2.0) * 25.0, 0.0), 100.0)
    flow = flow_rate_pct(strategy["net_flow_usd_m"], strategy["aum_usd_m"])
    flow_pts = min(max((flow + 5.0) * 10.0, 0.0), 100.0)
    sharpe = sharpe_like(strategy["ret_3y"], strategy["volatility_pct"])
    sharpe_pts = 0.0 if sharpe is None else min(max(sharpe * 100.0, 0.0), 100.0)
    return round(0.40 * exc_pts + 0.30 * flow_pts + 0.30 * sharpe_pts, 1)


def health_band(score):
    """Traffic-light band for the scorecard."""
    if score >= 70:
        return "Strong"
    if score >= 50:
        return "Watch"
    return "At Risk"


def strategy_kpis(strategy):
    """Full KPI row for one strategy."""
    return {
        "name": strategy["name"],
        "asset_class": strategy["asset_class"],
        "aum_usd_m": strategy["aum_usd_m"],
        "net_flow_usd_m": strategy["net_flow_usd_m"],
        "excess_1y": excess_return(strategy["ret_1y"], strategy["bench_1y"]),
        "excess_3y": excess_return(strategy["ret_3y"], strategy["bench_3y"]),
        "excess_5y": excess_return(strategy["ret_5y"], strategy["bench_5y"]),
        "flow_rate_pct": flow_rate_pct(strategy["net_flow_usd_m"], strategy["aum_usd_m"]),
        "sharpe_like": sharpe_like(strategy["ret_3y"], strategy["volatility_pct"]),
        "expense_ratio_pct": strategy["expense_ratio_pct"],
        "health_score": health_score(strategy),
        "health_band": health_band(health_score(strategy)),
    }


def suite_kpis(strategies):
    """Suite-level rollup: total AUM, total flows, mean excess return."""
    if not strategies:
        return {"total_aum_usd_m": 0.0, "total_flow_usd_m": 0.0,
                "mean_excess_3y": 0.0, "strategies": 0}
    kpis = [strategy_kpis(s) for s in strategies]
    return {
        "total_aum_usd_m": round(sum(s["aum_usd_m"] for s in strategies), 1),
        "total_flow_usd_m": round(sum(s["net_flow_usd_m"] for s in strategies), 1),
        "mean_excess_3y": round(
            sum(k["excess_3y"] for k in kpis) / len(kpis), 2),
        "strategies": len(strategies),
    }
