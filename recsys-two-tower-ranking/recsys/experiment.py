"""Online A/B experiment simulation.

Simulates a randomized experiment on the synthetic population and
analyses it the way a production experimentation platform would:

* randomized assignment (seeded, stratified by pre-period activity)
* CUPED variance reduction using a pre-period covariate
  (``CUPED``: Deng et al., 2013 -- adjust the outcome by the
  pre-period metric, ``Y_adj = Y - theta * (X - E[X])``)
* Welch's t-test on the adjusted metric (``scipy.stats.ttest_ind``,
  ``equal_var=False``) with a 95% confidence interval
* guardrail metrics: CTR, conversion rate, revenue per user
* a note on sequential monitoring: naive repeated peeking inflates the
  false-positive rate, so the analysis below reports a *single* look;
  in production use alpha-spending (O'Brien-Fleming) or a sequential
  probability ratio test instead of re-running this t-test daily.

All numbers are simulated on synthetic users. No real experiment was
run and no real users were exposed to any treatment.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


def simulate_experiment(
    n_users: int = 4000,
    base_ctr: float = 0.12,
    lift_ctr: float = 0.012,
    base_conversion: float = 0.02,
    lift_conversion: float = 0.002,
    avg_order_value: float = 45.0,
    seed: int = 42,
) -> pd.DataFrame:
    """Simulate per-user experiment outcomes.

    Each user has a pre-period click rate (the CUPED covariate). The
    treatment arm gets an additive lift on CTR and conversion. Revenue
    per user is derived from simulated purchases, not from real sales.
    """
    rng = np.random.default_rng(seed)
    # Stratified assignment by pre-period activity quartile, 50/50.
    pre_ctr = rng.beta(2.0, 14.0, size=n_users)
    quartile = pd.qcut(pre_ctr, 4, labels=False, duplicates="drop")
    treatment = np.zeros(n_users, dtype=int)
    for q in np.unique(quartile):
        idx = np.where(quartile == q)[0]
        rng.shuffle(idx)
        treatment[idx[: len(idx) // 2]] = 1

    n_impressions = rng.integers(20, 60, size=n_users)
    ctr = np.where(treatment == 1, base_ctr + lift_ctr, base_ctr)
    # Per-user CTR varies around the arm mean (beta-binomial style).
    user_ctr = rng.beta(ctr * 20, (1 - ctr) * 20)
    clicks = rng.binomial(n_impressions, np.clip(user_ctr, 0, 1))
    conv_rate = np.where(treatment == 1,
                         base_conversion + lift_conversion, base_conversion)
    purchases = rng.binomial(clicks, np.clip(conv_rate, 0, 1))
    revenue = purchases * rng.normal(avg_order_value, 12.0, size=n_users)
    revenue = np.clip(revenue, 0, None)

    return pd.DataFrame({
        "user_id": np.arange(n_users),
        "treatment": treatment,
        "pre_period_ctr": pre_ctr,
        "impressions": n_impressions,
        "clicks": clicks,
        "purchases": purchases,
        "revenue": revenue,
    })


def cuped_adjust(df: pd.DataFrame, metric: str, covariate: str = "pre_period_ctr"
                 ) -> pd.Series:
    """CUPED-adjust a metric using its pre-period covariate.

    theta = cov(Y, X) / var(X) estimated on the pooled sample; the
    adjusted metric is ``Y - theta * (X - mean(X))``.
    """
    y = df[metric].to_numpy(dtype=float)
    x = df[covariate].to_numpy(dtype=float)
    theta = float(np.cov(y, x, ddof=1)[0, 1] / np.var(x, ddof=1))
    return pd.Series(y - theta * (x - x.mean()), index=df.index,
                     name=f"{metric}_cuped")


def welch_test(control: np.ndarray, treatment: np.ndarray,
               alpha: float = 0.05) -> dict:
    """Welch's t-test with a confidence interval for the mean difference."""
    control = np.asarray(control, dtype=float)
    treatment = np.asarray(treatment, dtype=float)
    res = stats.ttest_ind(treatment, control, equal_var=False)
    diff = float(np.mean(treatment) - np.mean(control))
    se = float(np.sqrt(np.var(treatment, ddof=1) / len(treatment)
                       + np.var(control, ddof=1) / len(control)))
    # Welch-Satterthwaite degrees of freedom.
    v1 = np.var(treatment, ddof=1) / len(treatment)
    v0 = np.var(control, ddof=1) / len(control)
    dof = (v1 + v0) ** 2 / (v1 ** 2 / (len(treatment) - 1)
                            + v0 ** 2 / (len(control) - 1))
    crit = float(stats.t.ppf(1 - alpha / 2, dof))
    return {
        "mean_control": float(np.mean(control)),
        "mean_treatment": float(np.mean(treatment)),
        "diff": diff,
        "relative_lift_pct": float(100 * diff / np.mean(control))
        if np.mean(control) != 0 else float("nan"),
        "p_value": float(res.pvalue),
        "t_stat": float(res.statistic),
        "ci_low": diff - crit * se,
        "ci_high": diff + crit * se,
        "significant": bool(res.pvalue < alpha),
    }


def analyse_experiment(df: pd.DataFrame) -> dict:
    """Full experiment analysis: primary metric (CTR) with CUPED plus
    guardrails (conversion rate, revenue per user)."""
    df = df.copy()
    df["ctr"] = df["clicks"] / df["impressions"]
    df["conversion_rate"] = df["purchases"] / np.maximum(df["impressions"], 1)
    df["revenue_per_user"] = df["revenue"]
    df["ctr_cuped"] = cuped_adjust(df, "ctr")
    df["conversion_cuped"] = cuped_adjust(df, "conversion_rate")

    ctrl = df[df["treatment"] == 0]
    trt = df[df["treatment"] == 1]
    results: dict = {
        "n_control": int(len(ctrl)),
        "n_treatment": int(len(trt)),
        "primary_metric": "ctr (CUPED-adjusted)",
    }
    results["ctr"] = welch_test(ctrl["ctr_cuped"].to_numpy(),
                                trt["ctr_cuped"].to_numpy())
    results["ctr_raw"] = welch_test(ctrl["ctr"].to_numpy(),
                                    trt["ctr"].to_numpy())
    results["conversion_rate"] = welch_test(
        ctrl["conversion_cuped"].to_numpy(), trt["conversion_cuped"].to_numpy())
    results["revenue_per_user"] = welch_test(
        ctrl["revenue_per_user"].to_numpy(), trt["revenue_per_user"].to_numpy())
    # Guardrail rule: a metric is "red" if it is significantly negative.
    results["guardrails"] = {
        name: ("red" if (res["significant"] and res["diff"] < 0) else "green")
        for name, res in (("conversion_rate", results["conversion_rate"]),
                          ("revenue_per_user", results["revenue_per_user"]))
    }
    results["sequential_monitoring_note"] = (
        "Single-look analysis. Repeated daily peeking at this p-value "
        "inflates the false-positive rate; in production, use "
        "O'Brien-Fleming alpha-spending or an SPRT and pre-register the "
        "look schedule before the experiment starts."
    )
    return results
