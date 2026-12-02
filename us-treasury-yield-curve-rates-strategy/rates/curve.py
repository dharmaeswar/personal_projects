"""US Treasury yield-curve fitting (Nelson-Siegel) and curve-shape metrics.

All yields are decimals (0.04 = 4%). All market data in this package is
synthetic and seeded in code; nothing here is real market data.
"""

import math

# Tenors (years) used by the seeded demo curve.
BENCHMARK_TENORS = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 20.0, 30.0)


def nelson_siegel_yield(t, beta0, beta1, beta2, tau):
    """Nelson-Siegel zero yield at maturity t (years)."""
    if t <= 0:
        return beta0 + beta1
    x = t / tau
    exp_term = math.exp(-x)
    factor1 = (1.0 - exp_term) / x
    factor2 = factor1 - exp_term
    return beta0 + beta1 * factor1 + beta2 * factor2


def _solve_3x3(a, b):
    """Solve a 3x3 linear system by Gaussian elimination with pivoting."""
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise ValueError("singular system")
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, 3):
            f = m[r][col] / m[col][col]
            for c in range(col, 4):
                m[r][c] -= f * m[col][c]
    x = [0.0, 0.0, 0.0]
    for r in (2, 1, 0):
        s = m[r][3] - sum(m[r][c] * x[c] for c in range(r + 1, 3))
        x[r] = s / m[r][r]
    return x


def _fit_for_tau(tenors, yields, tau):
    """Least-squares betas for a fixed tau; returns (betas, rmse)."""
    rows = []
    for t in tenors:
        x = t / tau
        e = math.exp(-x)
        f1 = (1.0 - e) / x
        f2 = f1 - e
        rows.append((1.0, f1, f2))
    # Normal equations A^T A b = A^T y
    ata = [[sum(r[i] * r[j] for r in rows) for j in range(3)] for i in range(3)]
    aty = [sum(r[i] * y for r, y in zip(rows, yields)) for i in range(3)]
    betas = _solve_3x3(ata, aty)
    sse = sum(
        (y - nelson_siegel_yield(t, *betas, tau)) ** 2
        for t, y in zip(tenors, yields)
    )
    return betas, math.sqrt(sse / len(tenors))


def fit_nelson_siegel(tenors, yields):
    """Fit Nelson-Siegel by gridding tau and least squares for the betas.

    Returns dict with betas, tau, rmse (in yield units) and per-tenor
    fitted yields and residuals (basis points).
    """
    if len(tenors) != len(yields) or len(tenors) < 4:
        raise ValueError("need at least 4 tenor/yield pairs")
    best = None
    tau = 0.25
    while tau <= 5.001:
        betas, rmse = _fit_for_tau(tenors, yields, tau)
        if best is None or rmse < best[1]:
            best = (betas, rmse, tau)
        tau += 0.05
    betas, rmse, tau = best
    fitted = [nelson_siegel_yield(t, *betas, tau) for t in tenors]
    residuals_bp = [(y - f) * 10000.0 for y, f in zip(yields, fitted)]
    return {
        "beta0": betas[0],
        "beta1": betas[1],
        "beta2": betas[2],
        "tau": tau,
        "rmse_bp": rmse * 10000.0,
        "fitted": fitted,
        "residuals_bp": residuals_bp,
    }


def forward_rate(fit, t1, t2):
    """Implied forward rate between t1 and t2 from the fitted curve."""
    if t2 <= t1 or t1 < 0:
        raise ValueError("need 0 <= t1 < t2")
    y1 = nelson_siegel_yield(t1, fit["beta0"], fit["beta1"], fit["beta2"], fit["tau"])
    y2 = nelson_siegel_yield(t2, fit["beta0"], fit["beta1"], fit["beta2"], fit["tau"])
    return (y2 * t2 - y1 * t1) / (t2 - t1)


def curve_shape(fit):
    """Slope and curvature metrics (basis points) from the fitted curve."""
    y = lambda t: nelson_siegel_yield(t, fit["beta0"], fit["beta1"], fit["beta2"], fit["tau"])
    return {
        "2s10s_bp": (y(10.0) - y(2.0)) * 10000.0,
        "5s30s_bp": (y(30.0) - y(5.0)) * 10000.0,
        "2s5s_bp": (y(5.0) - y(2.0)) * 10000.0,
        "5s10s_bp": (y(10.0) - y(5.0)) * 10000.0,
        # 2s5s10s butterfly: belly yield minus the average of the wings.
        "2s5s10s_fly_bp": (y(5.0) - (y(2.0) + y(10.0)) / 2.0) * 10000.0,
        "10y_yield_pct": y(10.0) * 100.0,
        "2y_yield_pct": y(2.0) * 100.0,
    }


def par_yield_to_zero_curve(tenors, par_yields):
    """Bootstrap zero rates from annual par yields (simplified, annual coupons).

    Returns the zero rate per tenor. This is the textbook bootstrap on
    par yields; it is a teaching approximation, not a production pricer.
    """
    if len(tenors) != len(par_yields):
        raise ValueError("tenor/yield length mismatch")
    zeros = []
    for i, (t, y) in enumerate(zip(tenors, par_yields)):
        n = max(1, int(round(t)))
        # PV of coupons discounted at already-solved shorter zero rates.
        # Face value is 100, so the annual coupon in currency is y * 100.
        coupon_pv = 0.0
        for k in range(1, n):
            # interpolate the zero curve linearly for intermediate years
            zk = _interp_zero(tenors[:i], zeros, float(k))
            coupon_pv += (y * 100.0) / (1.0 + zk) ** k
        # Solve (100 + 100*y) / (1+z)^n = 100 - coupon_pv
        remaining = 100.0 - coupon_pv
        if remaining <= 0:
            raise ValueError("par yields inconsistent with bootstrap")
        z = ((100.0 + y * 100.0) / remaining) ** (1.0 / n) - 1.0
        zeros.append(z)
    return zeros


def _interp_zero(tenors, zeros, t):
    if not tenors:
        return 0.0
    if t <= tenors[0]:
        return zeros[0]
    if t >= tenors[-1]:
        return zeros[-1]
    for i in range(1, len(tenors)):
        if t <= tenors[i]:
            w = (t - tenors[i - 1]) / (tenors[i] - tenors[i - 1])
            return zeros[i - 1] + w * (zeros[i] - zeros[i - 1])
    return zeros[-1]
