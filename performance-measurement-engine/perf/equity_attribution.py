"""Equity attribution and risk decomposition for an equity analytics platform.

The Investment Analytics group at an asset manager needs three calculations
every day: how much of a portfolio's excess return came from sector
allocation versus stock selection, how much of its risk comes from factor
exposures versus stock-specific risk, and whether a stock-selection model
actually predicts forward returns. This module implements exactly those
three, on caller-supplied inputs, as pure functions with no vendor data:

- :func:`brinson_attribution` — Brinson-Fachler sector attribution.
  Allocation, selection and interaction effects that sum exactly to the
  portfolio's excess return over its benchmark.
- :func:`risk_decomposition` — factor risk decomposition. Portfolio
  variance split into per-factor contributions (from a factor covariance
  matrix and asset loadings) plus a stock-specific part, with per-asset
  variance contributions that also sum exactly to total variance.
- :func:`stock_selection_scores` — a stock-selection model as a
  weighted composite of cross-sectionally standardised (z-scored) factor
  values, plus :func:`information_coefficient`, the Pearson correlation
  between model scores and realised forward returns.
- :func:`tracking_error` — annualised or period tracking error from
  active weights and a covariance matrix.

All inputs are plain numbers supplied by the caller. The module holds no
Axioma/Barra risk-model data, no FactSet/Bloomberg portfolio analytics,
and no real holdings or returns: the demo and tests use small synthetic,
hand-computed cases so every golden value can be checked by hand.
"""

import math


def _check_weights_sum(weights, label, tol=1e-9):
    total = sum(weights)
    if abs(total - 1.0) > tol:
        raise ValueError("%s weights must sum to 1, got %r" % (label, total))


def brinson_attribution(sectors):
    """Brinson-Fachler attribution of excess return by sector.

    Each sector is a dict with ``sector``, ``portfolio_weight``,
    ``benchmark_weight``, ``portfolio_return`` and ``benchmark_return``.
    Portfolio and benchmark weights must each sum to 1. Returns a dict
    with per-sector allocation, selection and interaction effects, the
    portfolio and benchmark returns, and the totals — which reconcile
    exactly: allocation + selection + interaction == excess return.
    """
    sectors = list(sectors)
    if not sectors:
        raise ValueError("at least one sector is required")
    _check_weights_sum([s["portfolio_weight"] for s in sectors], "portfolio")
    _check_weights_sum([s["benchmark_weight"] for s in sectors], "benchmark")
    benchmark_return = sum(
        s["benchmark_weight"] * s["benchmark_return"] for s in sectors)
    portfolio_return = sum(
        s["portfolio_weight"] * s["portfolio_return"] for s in sectors)
    rows = []
    for s in sectors:
        wp = s["portfolio_weight"]
        wb = s["benchmark_weight"]
        rp = s["portfolio_return"]
        rb = s["benchmark_return"]
        rows.append({
            "sector": s["sector"],
            "allocation": (wp - wb) * (rb - benchmark_return),
            "selection": wb * (rp - rb),
            "interaction": (wp - wb) * (rp - rb),
        })
    total = {
        "allocation": sum(r["allocation"] for r in rows),
        "selection": sum(r["selection"] for r in rows),
        "interaction": sum(r["interaction"] for r in rows),
    }
    return {
        "sectors": rows,
        "portfolio_return": portfolio_return,
        "benchmark_return": benchmark_return,
        "excess_return": portfolio_return - benchmark_return,
        "allocation": total["allocation"],
        "selection": total["selection"],
        "interaction": total["interaction"],
    }


def _mat_vec(matrix, vector):
    return [sum(row[j] * vector[j] for j in range(len(vector)))
            for row in matrix]


def risk_decomposition(weights, factor_loadings, factor_covariance,
                       specific_variances):
    """Split portfolio variance into factor and stock-specific parts.

    ``weights`` has length n and sums to 1. ``factor_loadings`` is an
    n x k matrix of asset exposures to k factors. ``factor_covariance``
    is the k x k factor covariance matrix. ``specific_variances`` holds
    each asset's idiosyncratic variance. Returns total variance and
    volatility, the factor variance with a per-factor contribution
    (each factor's exposure times its marginal contribution, so the
    per-factor figures sum exactly to the factor variance), the
    specific variance, and each asset's variance contribution (which
    sums exactly to total variance).
    """
    n = len(weights)
    if n == 0:
        raise ValueError("at least one asset is required")
    _check_weights_sum(weights, "portfolio")
    if len(factor_loadings) != n or len(specific_variances) != n:
        raise ValueError("loadings and specific variances must match weights")
    k = len(factor_covariance)
    if any(len(row) != k for row in factor_covariance):
        raise ValueError("factor covariance matrix must be square")
    if any(len(row) != k for row in factor_loadings):
        raise ValueError("each asset needs one loading per factor")
    # Factor exposures of the portfolio: B'w.
    exposures = [sum(weights[i] * factor_loadings[i][j] for i in range(n))
                 for j in range(k)]
    # Marginal factor contributions: exposure * (Sigma_f * exposure).
    cov_times_exposure = _mat_vec(factor_covariance, exposures)
    factor_contributions = [exposures[j] * cov_times_exposure[j]
                            for j in range(k)]
    factor_variance = sum(factor_contributions)
    specific_variance = sum(weights[i] ** 2 * specific_variances[i]
                            for i in range(n))
    total_variance = factor_variance + specific_variance
    # Full covariance: B Sigma_f B' + diag(specific); asset contribution
    # is w_i * (Sigma w)_i.
    asset_contributions = []
    for i in range(n):
        cov_row_w = sum(
            factor_loadings[i][j] * cov_times_exposure[j] for j in range(k))
        cov_row_w += specific_variances[i] * weights[i]
        asset_contributions.append(weights[i] * cov_row_w)
    return {
        "total_variance": total_variance,
        "total_volatility": math.sqrt(total_variance),
        "factor_variance": factor_variance,
        "factor_contributions": factor_contributions,
        "factor_share": factor_variance / total_variance,
        "specific_variance": specific_variance,
        "specific_share": specific_variance / total_variance,
        "asset_variance_contributions": asset_contributions,
    }


def stock_selection_scores(stocks, factor_weights):
    """Score stocks from a multi-factor stock-selection model.

    ``stocks`` is a list of dicts with ``ticker`` and ``factors`` (a
    dict of factor name to raw value). ``factor_weights`` maps factor
    name to weight and must sum to 1. Each factor is standardised
    cross-sectionally (z-score, population standard deviation); a
    factor with zero cross-sectional spread scores 0 for every stock.
    Returns a list of (ticker, composite score) pairs in input order.
    """
    if not stocks:
        raise ValueError("at least one stock is required")
    _check_weights_sum(list(factor_weights.values()), "factor")
    names = list(factor_weights)
    z_scores = {name: [] for name in names}
    for name in names:
        values = [s["factors"][name] for s in stocks]
        mean = sum(values) / len(values)
        var = sum((v - mean) ** 2 for v in values) / len(values)
        std = math.sqrt(var)
        for v in values:
            z_scores[name].append(0.0 if std == 0 else (v - mean) / std)
    out = []
    for i, s in enumerate(stocks):
        score = sum(factor_weights[name] * z_scores[name][i]
                    for name in names)
        out.append((s["ticker"], score))
    return out


def information_coefficient(scores, forward_returns):
    """Pearson correlation between model scores and forward returns.

    The information coefficient of a stock-selection model: +1 means
    the model ranks next-period returns perfectly, -1 perfectly
    backwards, 0 no signal. Raises ValueError on mismatched lengths,
    fewer than two observations, or a series with no spread (an
    undefined correlation).
    """
    if len(scores) != len(forward_returns):
        raise ValueError("scores and forward returns must be aligned")
    if len(scores) < 2:
        raise ValueError("at least two observations are required")

    def _spread(values):
        mean = sum(values) / len(values)
        return mean, math.sqrt(
            sum((v - mean) ** 2 for v in values) / len(values))

    mean_s, std_s = _spread(list(scores))
    mean_r, std_r = _spread(list(forward_returns))
    if std_s == 0 or std_r == 0:
        raise ValueError("correlation is undefined for a constant series")
    cov = sum((s - mean_s) * (r - mean_r)
              for s, r in zip(scores, forward_returns)) / len(scores)
    return cov / (std_s * std_r)


def tracking_error(active_weights, covariance):
    """Tracking error from active weights and a covariance matrix.

    ``active_weights`` are portfolio minus benchmark weights (they sum
    to 0, not 1 — so no sum check here). ``covariance`` is the n x n
    asset covariance matrix. Returns sqrt(w' Sigma w).
    """
    n = len(active_weights)
    if n == 0:
        raise ValueError("at least one asset is required")
    if len(covariance) != n or any(len(row) != n for row in covariance):
        raise ValueError("covariance matrix must be n x n")
    variance = sum(active_weights[i]
                   * sum(covariance[i][j] * active_weights[j]
                         for j in range(n))
                   for i in range(n))
    if variance < 0:
        raise ValueError("covariance matrix gives negative variance")
    return math.sqrt(variance)
