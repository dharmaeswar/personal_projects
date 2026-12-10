"""Strategic/tactical asset-allocation backtest and risk-forecast monitor.

Added Dec 10, 2026 for New York Life (NYLIM) Quantitative Research
Analyst, Senior Associate (Req 95486): Python research toolkit, data
pipelines/backtesting, and developing, validating and monitoring
strategic/tactical allocation and risk-forecasting models.

All returns are synthetic and seeded in code. No real asset, index or
market data appears anywhere, and nothing here was used in production.
Standard library only, matching the rest of this project.
"""
import math
import random
import statistics

ASSETS = ("equities", "govt_bonds", "credit", "cash")
# Seeded monthly parameters (mean, vol, factor loadings) per asset class.
_PARAMS = {
    "equities": (0.006, 0.045, 1.00),
    "govt_bonds": (0.002, 0.012, -0.25),
    "credit": (0.0035, 0.018, 0.45),
    "cash": (0.0015, 0.001, 0.0),
}


def seeded_returns(months=120, seed=95486):
    """Deterministic synthetic monthly returns: {asset: [r_t, ...]}.

    A shared market factor induces realistic cross-asset correlation
    (equities/credit positive, govt bonds mildly negative).
    """
    if months < 24:
        raise ValueError("need at least 24 months for a backtest window")
    rng = random.Random(seed)
    out = {a: [] for a in ASSETS}
    for _ in range(months):
        factor = rng.gauss(0.0, 0.04)
        for asset in ASSETS:
            mean, vol, loading = _PARAMS[asset]
            idio_vol = math.sqrt(max(vol ** 2 - (loading * 0.04) ** 2, 1e-8))
            out[asset].append(mean + loading * factor + rng.gauss(0.0, idio_vol))
    return out


def covariance(returns, assets=ASSETS, shrinkage=0.2):
    """Sample covariance of monthly returns with diagonal shrinkage.

    Shrinking toward the diagonal (Ledoit-Wolf style, fixed intensity)
    keeps the estimate stable on short research windows.
    """
    if not 0.0 <= shrinkage <= 1.0:
        raise ValueError("shrinkage must be in [0, 1]")
    n = len(returns[assets[0]])
    means = {a: statistics.fmean(returns[a]) for a in assets}
    cov = {}
    for a in assets:
        for b in assets:
            c = sum((returns[a][t] - means[a]) * (returns[b][t] - means[b])
                    for t in range(n)) / (n - 1)
            if a != b:
                c *= (1.0 - shrinkage)
            cov[(a, b)] = c
    return cov


def portfolio_vol(weights, cov, assets=ASSETS):
    """Monthly portfolio volatility from weights and a covariance dict."""
    var = sum(weights[a] * weights[b] * cov[(a, b)]
              for a in assets for b in assets)
    return math.sqrt(max(var, 0.0))


def inverse_vol_weights(returns, assets=ASSETS, cap=0.60):
    """Risk-based strategic weights: inverse volatility, capped, renormalized.

    The cap is applied iteratively so no asset class dominates the
    strategic allocation; weights always sum to 1 and stay long-only.
    """
    if not 0.0 < cap <= 1.0:
        raise ValueError("cap must be in (0, 1]")
    vols = {a: statistics.pstdev(returns[a]) for a in assets}
    if any(v <= 0 for v in vols.values()):
        raise ValueError("asset with zero volatility in window")
    w = {a: 1.0 / vols[a] for a in assets}
    total = sum(w.values())
    w = {a: v / total for a, v in w.items()}
    for _ in range(50):
        over = [a for a in assets if w[a] > cap]
        if not over:
            break
        excess = sum(w[a] - cap for a in over)
        for a in over:
            w[a] = cap
        under = [a for a in assets if a not in over]
        base = sum(w[a] for a in under)
        if base <= 0:
            break
        for a in under:
            w[a] += excess * w[a] / base
    total = sum(w.values())
    return {a: v / total for a, v in w.items()}


def tactical_tilt(weights, signal, strength=0.05):
    """Apply a bounded tactical tilt toward the strongest signal asset.

    ``signal`` maps asset -> score (e.g. trailing excess return). The
    tilt moves at most ``strength`` of weight from the weakest-signal
    asset to the strongest, keeping the book long-only and fully invested.
    """
    if strength < 0:
        raise ValueError("strength must be non-negative")
    ranked = sorted(weights, key=lambda a: signal.get(a, 0.0))
    weakest, strongest = ranked[0], ranked[-1]
    move = min(strength, weights[weakest])
    out = dict(weights)
    out[weakest] -= move
    out[strongest] += move
    return out


def backtest_allocation(returns, train=36, step=12, cap=0.60, tilt=0.05):
    """Walk-forward backtest with no lookahead.

    Every ``step`` months, strategic inverse-vol weights (plus a tactical
    tilt on trailing 12-month excess return vs cash) are fit on the
    prior ``train`` months only, then held for the next ``step`` months.
    Returns realized monthly portfolio returns, the rebalance log, and
    the risk forecast made at each rebalance (annualized vol).
    """
    months = len(returns[ASSETS[0]])
    if train + step > months:
        raise ValueError("train + step exceeds available months")
    realized, log, forecasts = [], [], []
    t = train
    while t + step <= months:
        window = {a: returns[a][t - train:t] for a in ASSETS}
        weights = inverse_vol_weights(window, cap=cap)
        signal = {a: sum(window[a][-12:]) - sum(window["cash"][-12:])
                  for a in ASSETS}
        weights = tactical_tilt(weights, signal, strength=tilt)
        cov = covariance(window)
        forecast_vol = portfolio_vol(weights, cov) * math.sqrt(12)
        forecasts.append(forecast_vol)
        for k in range(step):
            realized.append(sum(weights[a] * returns[a][t + k] for a in ASSETS))
        log.append({"month": t, "weights": dict(weights),
                    "forecast_vol": forecast_vol})
        t += step
    return {"monthly_returns": realized, "rebalances": log,
            "forecast_vols": forecasts}


def validate_risk_forecast(backtest, step=12):
    """Compare forecast vol at each rebalance with realized vol after it.

    This is the model-validation step: a risk forecast that is biased
    (mean forecast/realized ratio far from 1) or noisy is flagged in
    plain terms rather than hidden.
    """
    realized = backtest["monthly_returns"]
    ratios = []
    for i, forecast in enumerate(backtest["forecast_vols"]):
        block = realized[i * step:(i + 1) * step]
        if len(block) < 2:
            continue
        realized_vol = statistics.pstdev(block) * math.sqrt(12)
        if realized_vol > 0:
            ratios.append(forecast / realized_vol)
    if not ratios:
        raise ValueError("no complete forecast blocks to validate")
    mean_ratio = statistics.fmean(ratios)
    return {
        "blocks": len(ratios),
        "mean_forecast_realized_ratio": mean_ratio,
        "min_ratio": min(ratios),
        "max_ratio": max(ratios),
        "biased": abs(mean_ratio - 1.0) > 0.35,
    }


def monitor_allocation(weights, target, tolerance=0.05):
    """Drift monitor: flag asset classes whose weight drifted from target."""
    flags = {}
    for asset in target:
        drift = weights.get(asset, 0.0) - target[asset]
        flags[asset] = {
            "drift": drift,
            "status": "BREACH" if abs(drift) > tolerance else "OK",
        }
    return flags


def allocation_summary(months=120, seed=95486):
    """End-to-end demo: backtest, validate the risk forecast, monitor drift."""
    returns = seeded_returns(months=months, seed=seed)
    bt = backtest_allocation(returns)
    monthly = bt["monthly_returns"]
    annual_return = (math.prod(1.0 + r for r in monthly)
                     ** (12.0 / len(monthly)) - 1.0)
    realized_vol = statistics.pstdev(monthly) * math.sqrt(12)
    validation = validate_risk_forecast(bt)
    first, last = bt["rebalances"][0]["weights"], bt["rebalances"][-1]["weights"]
    return {
        "assets": list(ASSETS),
        "rebalances": len(bt["rebalances"]),
        "backtest_months": len(monthly),
        "annualized_return": annual_return,
        "realized_vol": realized_vol,
        "mean_forecast_vol": statistics.fmean(bt["forecast_vols"]),
        "forecast_validation": validation,
        "first_weights": first,
        "last_weights": last,
        "drift_flags": monitor_allocation(last, first),
    }
