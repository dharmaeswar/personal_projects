"""SEO analytics: success metrics, root-cause decomposition, causal readout.

Added Dec 14, 2026 for the eBay SEO Data Scientist role (R0076343). The
questions an SEO analytics team answers daily: did organic clicks move,
was it impressions (visibility / ranking / demand) or CTR (snippet /
position / intent), and did our page change cause it or was it a search
engine algorithm update that hit every page group?

Design: a seeded synthetic daily panel of page groups. Treated groups get
a template/structured-data change on day ``change_day`` with a planted
CTR lift; an algorithm update on ``algo_day`` cuts impressions for ALL
groups (treated and control), which is exactly the confounder a naive
before/after read would blame on the launch. Estimators:

1. ``seo_metrics`` -- impressions, clicks, CTR, mean position and
   click-to-order conversion per group/period (the success-metric layer).
2. ``decompose_click_change`` -- exact split of a click change into an
   impressions effect and a CTR effect (root-cause first step).
3. ``seo_did_estimate`` -- difference-in-differences on log daily clicks
   (treated vs control, pre vs post change), which nets out the shared
   algorithm-update shock; Welch t-test on group-level changes, 95% CI.
4. ``forecast_baseline`` -- pre-period trend + day-of-week regression
   forecast for the post period, so actual-vs-expected is reported next
   to the causal estimate (predictive measurement, honestly labelled).

All data is synthetic and seeded. No real eBay, search-engine or user
data is used, and nothing here claims production SEO experience.
"""

import numpy as np
from scipy import stats

PLANTED_CTR_LIFT = 0.12       # +12% relative CTR on treated groups post-change
ALGO_IMPRESSION_SHOCK = -0.08  # -8% impressions, all groups, from algo_day
CHANGE_DAY = 42
ALGO_DAY = 49
N_DAYS = 70
N_TREATED = 30
N_CONTROL = 30


def generate_seo_panel(seed=7):
    """Seeded synthetic daily page-group panel with planted ground truth.

    Returns dict of arrays shaped (n_groups, n_days): impressions,
    clicks, position, orders, plus ``treated`` mask and day indices.
    """
    rng = np.random.default_rng(seed)
    n_groups = N_TREATED + N_CONTROL
    treated = np.array([True] * N_TREATED + [False] * N_CONTROL)
    base_impr = rng.lognormal(mean=9.0, sigma=0.5, size=n_groups)  # ~8k/day
    base_ctr = rng.uniform(0.02, 0.06, size=n_groups)
    base_pos = rng.uniform(2.0, 9.0, size=n_groups)
    dow = 1.0 + 0.15 * np.sin(2 * np.pi * np.arange(N_DAYS) / 7.0)
    trend = 1.0 + 0.001 * np.arange(N_DAYS)

    impressions = np.empty((n_groups, N_DAYS))
    clicks = np.empty((n_groups, N_DAYS))
    position = np.empty((n_groups, N_DAYS))
    orders = np.empty((n_groups, N_DAYS))
    for g in range(n_groups):
        algo = np.where(np.arange(N_DAYS) >= ALGO_DAY,
                        1.0 + ALGO_IMPRESSION_SHOCK, 1.0)
        mean_impr = base_impr[g] * dow * trend * algo
        impressions[g] = rng.poisson(mean_impr)
        ctr = np.full(N_DAYS, base_ctr[g])
        if treated[g]:
            ctr[CHANGE_DAY:] *= 1.0 + PLANTED_CTR_LIFT
        clicks[g] = rng.binomial(impressions[g].astype(int),
                                 np.clip(ctr, 0, 1))
        pos = base_pos[g] + rng.normal(0, 0.15, N_DAYS)
        if treated[g]:
            pos[CHANGE_DAY:] -= 0.4  # template change also improves rank a bit
        position[g] = np.clip(pos, 1.0, None)
        orders[g] = rng.binomial(clicks[g].astype(int), 0.05)
    return {
        "impressions": impressions, "clicks": clicks,
        "position": position, "orders": orders, "treated": treated,
        "change_day": CHANGE_DAY, "algo_day": ALGO_DAY, "n_days": N_DAYS,
        "planted_ctr_lift": PLANTED_CTR_LIFT,
        "algo_impression_shock": ALGO_IMPRESSION_SHOCK,
    }


def seo_metrics(panel, mask, day_slice):
    """Success metrics for a set of page groups over a day window."""
    impr = panel["impressions"][mask][:, day_slice].sum()
    clicks = panel["clicks"][mask][:, day_slice].sum()
    orders = panel["orders"][mask][:, day_slice].sum()
    pos = panel["position"][mask][:, day_slice]
    w = panel["impressions"][mask][:, day_slice]
    n_days = panel["impressions"][mask][:, day_slice].shape[1]
    return {
        "impressions": float(impr),
        "clicks": float(clicks),
        "days": int(n_days),
        "impressions_per_day": float(impr / n_days),
        "clicks_per_day": float(clicks / n_days),
        "ctr": float(clicks / impr) if impr else 0.0,
        "mean_position_impression_weighted": float((pos * w).sum() / w.sum()),
        "orders": float(orders),
        "click_to_order_rate": float(orders / clicks) if clicks else 0.0,
    }


def decompose_click_change(pre, post):
    """Exact split of click change into impressions vs CTR effects.

    clicks/day = impressions/day x CTR, so with pre-period CTR as base:
    impressions effect = (I_post - I_pre) * CTR_pre and CTR effect =
    I_post * (CTR_post - CTR_pre) on per-day rates (windows may differ in
    length); the two sum exactly to the per-day click change.
    """
    d_clicks = post["clicks_per_day"] - pre["clicks_per_day"]
    impr_effect = (post["impressions_per_day"]
                   - pre["impressions_per_day"]) * pre["ctr"]
    ctr_effect = post["impressions_per_day"] * (post["ctr"] - pre["ctr"])
    return {
        "click_change": float(d_clicks),
        "impressions_effect": float(impr_effect),
        "ctr_effect": float(ctr_effect),
        "check_sum": float(impr_effect + ctr_effect),
        "dominant_driver": ("ctr" if abs(ctr_effect) > abs(impr_effect)
                            else "impressions"),
    }


def seo_did_estimate(panel):
    """DiD on log mean daily clicks: treated vs control, pre vs post.

    Log scale makes the estimate a relative lift; the shared algorithm
    shock cancels because it hits both arms. Welch t-test on the
    group-level log changes.
    """
    cd = panel["change_day"]
    log_clicks = np.log(panel["clicks"] + 1.0)
    change = log_clicks[:, cd:].mean(axis=1) - log_clicks[:, :cd].mean(axis=1)
    d_t = change[panel["treated"]]
    d_c = change[~panel["treated"]]
    est = float(d_t.mean() - d_c.mean())
    se = float(np.sqrt(d_t.var(ddof=1) / len(d_t)
                       + d_c.var(ddof=1) / len(d_c)))
    _, p_value = stats.ttest_ind(d_t, d_c, equal_var=False)
    return {
        "estimate_log": est,
        "estimate_pct": float(np.expm1(est) * 100),
        "se": se,
        "ci_95_pct": (float(np.expm1(est - 1.96 * se) * 100),
                      float(np.expm1(est + 1.96 * se) * 100)),
        "p_value": float(p_value),
        "treated_change_pct": float(np.expm1(d_t.mean()) * 100),
        "control_change_pct": float(np.expm1(d_c.mean()) * 100),
    }


def forecast_baseline(panel, mask):
    """Trend + day-of-week OLS on pre-period daily clicks, forecast post.

    Predictive measurement only: it says what clicks were expected to be,
    not what caused any gap. The causal claim comes from the DiD.
    """
    cd = panel["change_day"]
    daily = panel["clicks"][mask].sum(axis=0).astype(float)
    days = np.arange(panel["n_days"])
    dow = np.eye(7)[days % 7][:, 1:]  # drop one level
    X = np.column_stack([np.ones(panel["n_days"]), days, dow])
    coef, *_ = np.linalg.lstsq(X[:cd], daily[:cd], rcond=None)
    forecast = X[cd:] @ coef
    actual = daily[cd:]
    return {
        "forecast_post_clicks": float(forecast.sum()),
        "actual_post_clicks": float(actual.sum()),
        "actual_vs_forecast_pct": float((actual.sum() / forecast.sum() - 1) * 100),
        "pre_period_mape_pct": float(
            np.mean(np.abs(daily[:cd] - X[:cd] @ coef) / daily[:cd]) * 100),
    }


def seo_analytics_report(seed=7):
    """One-call SEO readout on the seeded panel; returns a plain dict."""
    panel = generate_seo_panel(seed=seed)
    cd = panel["change_day"]
    treated_pre = seo_metrics(panel, panel["treated"], slice(0, cd))
    treated_post = seo_metrics(panel, panel["treated"], slice(cd, None))
    control_pre = seo_metrics(panel, ~panel["treated"], slice(0, cd))
    control_post = seo_metrics(panel, ~panel["treated"], slice(cd, None))
    did = seo_did_estimate(panel)
    return {
        "treated_pre": treated_pre, "treated_post": treated_post,
        "control_pre": control_pre, "control_post": control_post,
        "treated_decomposition": decompose_click_change(treated_pre, treated_post),
        "control_decomposition": decompose_click_change(control_pre, control_post),
        "did": did,
        "treated_forecast": forecast_baseline(panel, panel["treated"]),
        "planted_ctr_lift_pct": PLANTED_CTR_LIFT * 100,
        "algo_impression_shock_pct": ALGO_IMPRESSION_SHOCK * 100,
        "recommendation": ("SHIP" if did["p_value"] < 0.05
                           and did["estimate_pct"] > 0 else "HOLD"),
    }
