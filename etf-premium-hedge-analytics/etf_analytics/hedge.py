"""Hedge selection for a fixed-income ETF across rates, credit and
securitized exposures.

Fits an OLS regression of daily ETF returns on hedge-factor returns
(rates factor, credit factor, securitized factor).  The fitted
coefficients are the hedge ratios: the notional of each hedge
instrument per unit of ETF exposure.  R-squared measures how much of
the ETF's daily move the hedges explain.
"""

import math


def _mean(xs):
    return sum(xs) / len(xs)


def _variance(xs):
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs)


def _covariance(xs, ys):
    mx, my = _mean(xs), _mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys))


def fit_hedge_ratios(etf_returns, factor_returns):
    """OLS hedge ratios for three factors.

    factor_returns is a dict of factor name -> list of daily returns,
    same length as etf_returns.  Returns {factor: ratio} plus
    intercept, r_squared and residual standard deviation.
    """
    names = list(factor_returns.keys())
    if len(names) != 3:
        raise ValueError("exactly three hedge factors are required")
    n = len(etf_returns)
    if n < 10 or any(len(v) != n for v in factor_returns.values()):
        raise ValueError("factor series must match etf_returns length (>= 10)")
    xs = [factor_returns[name] for name in names]
    # Normal equations: (X'X) beta = X'y with an intercept column.
    cols = [[1.0] * n] + xs
    k = 4
    xtx = [[sum(cols[i][t] * cols[j][t] for t in range(n)) for j in range(k)] for i in range(k)]
    xty = [sum(cols[i][t] * etf_returns[t] for t in range(n)) for i in range(k)]
    beta = _solve_4x4(xtx, xty)
    fitted = [sum(beta[j] * cols[j][t] for j in range(k)) for t in range(n)]
    residuals = [etf_returns[t] - fitted[t] for t in range(n)]
    ss_res = sum(r * r for r in residuals)
    ss_tot = _variance(etf_returns)  # _variance returns the sum of squared deviations
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    resid_sd = math.sqrt(ss_res / max(n - k, 1))
    out = {"intercept": round(beta[0], 6)}
    for i, name in enumerate(names):
        out[name] = round(beta[i + 1], 4)
    out["r_squared"] = round(r2, 4)
    out["residual_sd"] = round(resid_sd, 6)
    return out


def _solve_4x4(a, b):
    n = 4
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            raise ValueError("singular factor matrix: hedge factors are collinear")
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            for c in range(col, n + 1):
                m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def hedge_notional(etf_notional, ratio):
    """Hedge instrument notional for a given ETF notional and ratio."""
    return etf_notional * ratio


def residual_risk_pct(r_squared):
    """Share of daily variance the hedges do NOT explain, in percent."""
    return round((1.0 - r_squared) * 100.0, 2)
