"""Liquidity risk monitoring: GARCH vol forecasts, EVT tail risk and
liquidity stress testing for the cleared portfolio.

Built for the CME Group — Liquidity Risk Associate role (Req 34883):
daily liquidity risk monitoring, liquidity stress testing, and the
quantitative models behind them (VaR, EVT, GARCH).

All market data is synthetic and seeded. No real prices, positions or
clearing-house data are used.
"""

from __future__ import annotations

import math
import random

# GARCH(1,1) truth used to seed the synthetic return series. The fitter
# below does NOT see these values; it estimates them from the series.
TRUE_OMEGA = 0.000004
TRUE_ALPHA = 0.08
TRUE_BETA = 0.90


def seeded_returns(days: int = 1000, seed: int = 11) -> list[float]:
    """Daily portfolio returns from a GARCH(1,1) process (seeded).

    Volatility clusters: a large shock raises tomorrow's conditional
    variance, which is exactly the behaviour a liquidity desk watches
    when margin calls can spike after a volatile day.
    """
    rng = random.Random(seed)
    var = TRUE_OMEGA / (1 - TRUE_ALPHA - TRUE_BETA)
    out: list[float] = []
    for _ in range(days):
        shock = rng.gauss(0, 1)
        ret = math.sqrt(var) * shock
        out.append(ret)
        var = TRUE_OMEGA + TRUE_ALPHA * ret * ret + TRUE_BETA * var
    return out


def _garch_loglik(returns: list[float], alpha: float, beta: float) -> float:
    """Gaussian log-likelihood of a GARCH(1,1) fit (omega profiled out)."""
    n = len(returns)
    mean_sq = sum(r * r for r in returns) / n
    omega = mean_sq * (1 - alpha - beta)
    if omega <= 0:
        return float("-inf")
    var = mean_sq
    ll = 0.0
    for r in returns:
        ll += -0.5 * (math.log(2 * math.pi * var) + (r * r) / var)
        var = omega + alpha * r * r + beta * var
        if var <= 0:
            return float("-inf")
    return ll


def fit_garch(returns: list[float]) -> dict:
    """Estimate GARCH(1,1) by grid search over (alpha, beta).

    Returns the fitted omega/alpha/beta, the log-likelihood, the
    unconditional (long-run) daily vol and the 1-day-ahead vol forecast.
    Grid search is deterministic: same input, same fit.
    """
    best = None
    alpha = 0.02
    while alpha <= 0.2001:
        beta = 0.70
        while beta <= 0.9701:
            if alpha + beta < 0.99:
                ll = _garch_loglik(returns, alpha, beta)
                if best is None or ll > best["log_likelihood"]:
                    best = {"alpha": round(alpha, 2), "beta": round(beta, 2),
                            "log_likelihood": ll}
            beta += 0.01
        alpha += 0.01
    n = len(returns)
    mean_sq = sum(r * r for r in returns) / n
    omega = mean_sq * (1 - best["alpha"] - best["beta"])
    last_var = mean_sq
    for r in returns:
        last_var = omega + best["alpha"] * r * r + best["beta"] * last_var
    forecast_var = omega + best["alpha"] * returns[-1] ** 2 + best["beta"] * last_var
    best["omega"] = omega
    best["long_run_daily_vol"] = math.sqrt(mean_sq)
    best["forecast_daily_vol"] = math.sqrt(forecast_var)
    best["forecast_annual_vol"] = math.sqrt(forecast_var * 252)
    return best


def evt_tail(losses: list[float], confidence: float = 0.99) -> dict:
    """Peaks-over-threshold tail risk on a loss series.

    Threshold = 95th percentile loss. Hill estimator for the tail index
    xi from the exceedances; VaR and Expected Shortfall at the requested
    confidence from the POT formula. ES must exceed VaR by construction.
    """
    ordered = sorted(losses)
    n = len(ordered)
    threshold = ordered[int(0.95 * n)]
    exceed = [x - threshold for x in ordered if x > threshold]
    k = len(exceed)
    if k < 5:
        raise ValueError("too few exceedances for an EVT fit")
    hill = sum(math.log(1 + e / threshold) for e in exceed) / k
    xi = max(hill, 0.01)
    tail_prob = k / n
    var = threshold * ((1 - confidence) / tail_prob) ** (-xi)
    es = var / (1 - xi) if xi < 1 else var * 2.0
    return {
        "threshold_95": threshold,
        "exceedances": k,
        "tail_index_xi": xi,
        "var": var,
        "expected_shortfall": es,
        "confidence": confidence,
    }


def liquidity_stress(
    stress_losses: dict[str, float],
    initial_margin: float,
    liquid_resources: float,
) -> dict:
    """Liquidity coverage under each stress scenario.

    A stress loss is a variation-margin call the clearinghouse must be
    able to fund that day. Liquidity coverage ratio (LCR) = liquid
    resources / stressed outflow; a scenario breaches when LCR < 1.
    The funding gap is the shortfall that would need a credit line.
    """
    scenarios = {}
    worst_outflow = 0.0
    for name, loss in stress_losses.items():
        outflow = loss
        lcr = liquid_resources / outflow if outflow > 0 else float("inf")
        gap = max(outflow - liquid_resources, 0.0)
        scenarios[name] = {
            "variation_margin_call": outflow,
            "liquidity_coverage_ratio": lcr,
            "funding_gap": gap,
            "breach": lcr < 1.0,
        }
        worst_outflow = max(worst_outflow, outflow)
    total_requirement = initial_margin + worst_outflow
    return {
        "scenarios": scenarios,
        "worst_outflow": worst_outflow,
        "liquid_resources": liquid_resources,
        "initial_margin": initial_margin,
        "total_requirement": total_requirement,
        "worst_lcr": liquid_resources / worst_outflow if worst_outflow > 0 else float("inf"),
        "worst_funding_gap": max(worst_outflow - liquid_resources, 0.0),
        "any_breach": any(s["breach"] for s in scenarios.values()),
    }
