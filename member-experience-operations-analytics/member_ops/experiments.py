"""Experimentation and causal inference: A/B tests, quasi-experiments.

Standard-library only. The t-distribution CDF uses the regularised
incomplete beta function (Numerical Recipes continued fraction), so no
SciPy dependency is needed.
"""

import math
import statistics

SQRT2 = math.sqrt(2.0)


def norm_cdf(x):
    """Standard normal CDF."""
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, 200):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (a + b + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-7:
            break
    return h


def _betainc(a, b, x):
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_cdf(t, df):
    """CDF of the Student t distribution with ``df`` degrees of freedom."""
    x = df / (df + t * t)
    ib = _betainc(df / 2.0, 0.5, x)
    return 1.0 - 0.5 * ib if t >= 0 else 0.5 * ib


def two_proportion_ztest(a_success, a_n, b_success, b_n):
    """Two-proportion z-test, b minus a. Returns a result dict."""
    if a_n == 0 or b_n == 0:
        return None
    pa = a_success / a_n
    pb = b_success / b_n
    pooled = (a_success + b_success) / (a_n + b_n)
    se = math.sqrt(pooled * (1 - pooled) * (1.0 / a_n + 1.0 / b_n))
    diff = pb - pa
    if se == 0:
        return {"diff": diff, "se": 0.0, "z": 0.0, "p": 1.0,
                "ci_low": diff, "ci_high": diff}
    z = diff / se
    p = 2.0 * (1.0 - norm_cdf(abs(z)))
    half = 1.96 * se
    return {"diff": diff, "se": se, "z": z, "p": p,
            "ci_low": diff - half, "ci_high": diff + half}


def welch_ttest(a_values, b_values):
    """Welch two-sample t-test, b minus a. Returns a result dict."""
    if len(a_values) < 2 or len(b_values) < 2:
        return None
    ma = statistics.mean(a_values)
    mb = statistics.mean(b_values)
    va = statistics.variance(a_values)
    vb = statistics.variance(b_values)
    na, nb = len(a_values), len(b_values)
    se = math.sqrt(va / na + vb / nb)
    diff = mb - ma
    if se == 0:
        return {"diff": diff, "se": 0.0, "t": 0.0, "df": 1.0, "p": 1.0,
                "ci_low": diff, "ci_high": diff}
    t = diff / se
    num = (va / na + vb / nb) ** 2
    den = (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)
    df = num / den if den else 1.0
    p = 2.0 * (1.0 - t_cdf(abs(t), df))
    # 95% CI with a normal approximation for large samples.
    half = 1.96 * se
    return {"diff": diff, "se": se, "t": t, "df": df, "p": p,
            "ci_low": diff - half, "ci_high": diff + half}


def sample_size_proportion(p1, p2, alpha=0.05, power=0.8):
    """Per-variant sample size for a two-proportion test (normal approx)."""
    z_a = 1.96 if alpha == 0.05 else abs(_norm_ppf(1 - alpha / 2))
    z_b = 0.84 if power == 0.8 else abs(_norm_ppf(power))
    p_bar = (p1 + p2) / 2.0
    num = (z_a * math.sqrt(2 * p_bar * (1 - p_bar))
           + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - p1) ** 2)


def _norm_ppf(p):
    """Inverse normal CDF (Acklam's approximation)."""
    a = [-3.969683028665376e+01, 2.209460984245205e+02,
         -2.759285984469534e+02, 1.383577518672690e+02,
         -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02,
         -1.556989798598866e+02, 6.680131188771972e+01,
         -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01,
         -2.400758277161838e+00, -2.549732539343734e+00,
         4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01,
         2.445134137142996e+00, 3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    q = math.sqrt(-2 * math.log(1 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
        ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)


def srm_check(counts):
    """Sample-ratio-mismatch chi-square check on observed split counts.

    ``counts`` is a list of observed counts per variant; the expected split
    is uniform. Returns (chi2, p) for the 1-df case (two variants).
    """
    n = sum(counts)
    k = len(counts)
    if n == 0 or k < 2:
        return None
    expected = n / k
    chi2 = sum((c - expected) ** 2 / expected for c in counts)
    # chi-square with k-1 df; exact for k == 2 via the normal CDF.
    if k == 2:
        p = 2.0 * (1.0 - norm_cdf(math.sqrt(chi2)))
    else:
        p = None  # only the 2-variant p-value is implemented
    return {"chi2": chi2, "df": k - 1, "p": p}


def ab_test(contacts, metric="first_contact_resolution", weeks=None):
    """A/B test on the randomised agent-tooling flag.

    ``metric`` is a boolean field (proportion test) or a numeric field
    (Welch t-test). Returns the test dict plus group sizes.
    """
    cs = [c for c in contacts if c["agent_handled"]]
    if weeks is not None:
        cs = [c for c in cs if c["week"] in weeks]
    if not cs:
        return {"n_control": 0, "n_treatment": 0}
    control = [c for c in cs if not c["treatment"]]
    treated = [c for c in cs if c["treatment"]]
    result = {"n_control": len(control), "n_treatment": len(treated)}
    if isinstance(cs[0][metric], bool):
        a = sum(1 for c in control if c[metric])
        b = sum(1 for c in treated if c[metric])
        result.update(two_proportion_ztest(a, len(control), b, len(treated)))
        result["control_rate"] = a / len(control) if control else None
        result["treatment_rate"] = b / len(treated) if treated else None
    else:
        result.update(welch_ttest([c[metric] for c in control],
                                  [c[metric] for c in treated]))
        result["control_mean"] = statistics.mean(
            c[metric] for c in control) if control else None
        result["treatment_mean"] = statistics.mean(
            c[metric] for c in treated) if treated else None
    return result


def did_estimate(contacts, treated_group, metric="contained",
                pre_weeks=(1, 6), post_weeks=(7, 12), group_key="product"):
    """Difference-in-differences for a non-randomised rollout.

    ``treated_group`` is the value of ``group_key`` that received the change
    in the post period; all other values are the comparison group. ``metric``
    is a boolean field. Returns the DiD estimate with an approximate SE
    from the four group proportions.
    """
    def rate(group_value, weeks):
        cs = [c for c in contacts
              if c[group_key] == group_value and weeks[0] <= c["week"] <= weeks[1]]
        if not cs:
            return None, 0
        return sum(1 for c in cs if c[metric]) / len(cs), len(cs)

    t_pre, n_t_pre = rate(treated_group, pre_weeks)
    t_post, n_t_post = rate(treated_group, post_weeks)
    others = sorted({c[group_key] for c in contacts} - {treated_group})
    c_pre, n_c_pre = None, 0
    c_post, n_c_post = None, 0
    c_pre_n, c_post_n = 0, 0
    pre_num = post_num = 0
    for g in others:
        r, n = rate(g, pre_weeks)
        if r is not None:
            pre_num += r * n
            c_pre_n += n
        r, n = rate(g, post_weeks)
        if r is not None:
            post_num += r * n
            c_post_n += n
    c_pre = pre_num / c_pre_n if c_pre_n else None
    c_post = post_num / c_post_n if c_post_n else None
    if None in (t_pre, t_post, c_pre, c_post):
        return None
    did = (t_post - t_pre) - (c_post - c_pre)
    # Approximate SE: sum of binomial variances of the four cells.
    def var(p, n):
        return p * (1 - p) / n if n else 0.0
    se = math.sqrt(var(t_pre, n_t_pre) + var(t_post, n_t_post)
                   + var(c_pre, c_pre_n) + var(c_post, c_post_n))
    return {"did": did, "se": se,
            "ci_low": did - 1.96 * se, "ci_high": did + 1.96 * se,
            "treated_pre": t_pre, "treated_post": t_post,
            "control_pre": c_pre, "control_post": c_post,
            "n_treated_pre": n_t_pre, "n_treated_post": n_t_post,
            "n_control_pre": c_pre_n, "n_control_post": c_post_n}
