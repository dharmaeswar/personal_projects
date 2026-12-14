"""Risk-model validation: VaR / expected-shortfall benchmarks, Kupiec
back-testing, stress sensitivity and a lifecycle review summary.

Mirrors model-risk practice for risk models (VaR, stress testing,
counterparty credit risk): conceptual-soundness checks, sensitivity
analysis, implementation verification against an independent benchmark,
and ongoing performance review. All inputs are plain return/loss series;
nothing here claims production use.
"""
import math


def _check_series(values, name="series"):
    vals = [float(v) for v in values]
    if len(vals) < 20:
        raise ValueError(f"{name} needs at least 20 observations")
    if any(math.isnan(v) or math.isinf(v) for v in vals):
        raise ValueError(f"{name} contains non-finite values")
    return vals


def _quantile(sorted_vals, q):
    if not 0.0 < q < 1.0:
        raise ValueError("q must be in (0, 1)")
    pos = q * (len(sorted_vals) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    if lo == hi:
        return sorted_vals[int(pos)]
    return sorted_vals[lo] * (hi - pos) + sorted_vals[hi] * (pos - lo)


def historical_var_es(losses, confidence=0.99):
    """Historical-simulation VaR and expected shortfall of a loss series
    (positive = loss). Independent benchmark for a production VaR model."""
    vals = sorted(_check_series(losses, "losses"))
    var = _quantile(vals, confidence)
    tail = [v for v in vals if v >= var]
    es = sum(tail) / len(tail) if tail else var
    return {"var": var, "expected_shortfall": es, "confidence": confidence,
            "tail_observations": len(tail)}


def parametric_var_es(losses, confidence=0.99):
    """Normal (variance-covariance) VaR/ES benchmark. Comparing it with the
    historical benchmark exposes fat-tail / non-normality model risk."""
    vals = _check_series(losses, "losses")
    n = len(vals)
    mu = sum(vals) / n
    sigma = math.sqrt(sum((v - mu) ** 2 for v in vals) / (n - 1))
    # Acklam inverse-normal approximation is overkill; use statistics.
    from statistics import NormalDist
    nd = NormalDist()
    z = nd.inv_cdf(confidence)
    var = mu + z * sigma
    es = mu + sigma * nd.pdf(z) / (1.0 - confidence)
    return {"var": var, "expected_shortfall": es, "confidence": confidence,
            "mean": mu, "sigma": sigma}


def kupiec_backtest(exceedances, observations, confidence=0.99):
    """Kupiec proportion-of-failures likelihood-ratio test for VaR
    exceedances. Returns LR statistic and pass/fail at the 5% level
    (chi-square 1 dof critical value 3.841)."""
    if observations <= 0 or not 0 <= exceedances <= observations:
        raise ValueError("invalid exceedance count")
    p = 1.0 - confidence
    x, n = exceedances, observations
    def ll(prob, k):
        if k == 0:
            return (n - k) * math.log(1.0 - prob) if prob < 1 else 0.0
        if k == n:
            return k * math.log(prob) if prob > 0 else 0.0
        return k * math.log(prob) + (n - k) * math.log(1.0 - prob)
    lr = -2.0 * (ll(p, x) - ll(x / n if 0 < x < n else (0.0 if x == 0 else 1.0), x))
    return {"exceedances": x, "observations": n,
            "expected_rate": p, "observed_rate": x / n,
            "lr_statistic": max(lr, 0.0), "pass_5pct": lr <= 3.841}


def stress_sensitivity(losses, shocks=(0.5, 1.0, 2.0), confidence=0.99):
    """Scale the loss series by shock multipliers (e.g. volatility
    doubling) and recompute historical VaR/ES: sensitivity of the risk
    measure to stressed market conditions."""
    base = historical_var_es(losses, confidence)
    rows = []
    for s in shocks:
        if s <= 0:
            raise ValueError("shocks must be positive")
        r = historical_var_es([v * s for v in losses], confidence)
        rows.append({"shock": s, "var": r["var"],
                     "expected_shortfall": r["expected_shortfall"],
                     "var_change_pct": (r["var"] / base["var"] - 1.0) * 100.0
                     if base["var"] else 0.0})
    return rows


def benchmark_comparison(losses, production_var, confidence=0.99,
                         tolerance_pct=15.0):
    """Implementation verification: compare a production model's VaR with
    independent historical and parametric benchmarks; flag divergence
    beyond tolerance for model-owner follow-up."""
    hist = historical_var_es(losses, confidence)["var"]
    para = parametric_var_es(losses, confidence)["var"]
    def div(bench):
        return (production_var / bench - 1.0) * 100.0 if bench else 0.0
    return {"production_var": production_var, "historical_var": hist,
            "parametric_var": para,
            "divergence_vs_historical_pct": div(hist),
            "divergence_vs_parametric_pct": div(para),
            "within_tolerance": abs(div(hist)) <= tolerance_pct}


def risk_model_review(losses, production_var_series, confidence=0.99):
    """Lifecycle review summary: exceedance back-test of the production
    VaR series against realised losses, benchmark comparison on the
    latest window, and stress sensitivity. Returns a plain dict a
    validation report can embed."""
    realised = _check_series(losses, "losses")
    var_series = [float(v) for v in production_var_series]
    if len(var_series) != len(realised):
        raise ValueError("VaR series must align with realised losses")
    exceed = sum(1 for loss, var in zip(realised, var_series) if loss > var)
    return {
        "backtest": kupiec_backtest(exceed, len(realised), confidence),
        "benchmark": benchmark_comparison(realised, var_series[-1], confidence),
        "stress": stress_sensitivity(realised, confidence=confidence),
        "es_ge_var": historical_var_es(realised, confidence)[
            "expected_shortfall"] >= historical_var_es(realised, confidence)["var"],
    }
