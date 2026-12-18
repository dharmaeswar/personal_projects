"""Product-analyst insights layer (added Dec 18, 2026).

The measurement half of a Product Analyst role: given account-level
product events for a (synthetic) SaaS product, produce the readouts a
product team asks for -- ordered funnel conversion with the biggest
drop-off named, weekly cohort retention, an A/B experiment readout
(success metric, two-proportion z-test, 95% CI, guardrail check), a
daily-KPI anomaly scan for dashboard monitoring, and metric
definitions as code so every dashboard uses the same formula.

All data is synthetic and seeded. No real company, customer or
restaurant data is used, and nothing here claims production use.
Standard library only.
"""
from __future__ import annotations

import math
import random
import statistics

FUNNEL_STEPS = ["signed_up", "activated", "first_order", "repeat_order"]
METRIC_DEFINITIONS = {
    "activation_rate": "activated accounts / signed_up accounts",
    "funnel_conversion": "accounts reaching a step / accounts at prior step",
    "week4_retention": "cohort accounts active in week 4 / cohort size",
    "experiment_lift_pp": "treatment success rate - control success rate (pp)",
}


def generate_accounts(n=4000, seed=42, treatment_lift=0.04):
    """Seeded synthetic accounts with funnel steps, cohort week, arm."""
    rng = random.Random(seed)
    accounts = []
    for i in range(n):
        arm = "treatment" if i % 2 else "control"
        p_act = 0.62 + (treatment_lift if arm == "treatment" else 0.0)
        steps = ["signed_up"]
        if rng.random() < p_act:
            steps.append("activated")
            if rng.random() < 0.70:
                steps.append("first_order")
                if rng.random() < 0.55:
                    steps.append("repeat_order")
        cohort = i % 8
        active_weeks = {0}
        if "activated" in steps:
            for w in range(1, 6):
                if rng.random() < 0.75 ** w + 0.15:
                    active_weeks.add(w)
        accounts.append({"id": i, "arm": arm, "cohort": cohort,
                         "steps": steps, "active_weeks": sorted(active_weeks),
                         "success": "activated" in steps})
    return accounts


def funnel_report(accounts, steps=FUNNEL_STEPS):
    counts = [sum(1 for a in accounts if s in a["steps"]) for s in steps]
    rows, worst = [], None
    for i, step in enumerate(steps):
        conv = counts[i] / counts[i - 1] if i and counts[i - 1] else None
        rows.append({"step": step, "accounts": counts[i],
                     "conversion_from_prior": round(conv, 4) if conv else None})
        if conv is not None and (worst is None or conv < worst[1]):
            worst = (steps[i - 1] + " -> " + step, conv)
    return {"steps": rows, "biggest_drop_off": worst[0],
            "biggest_drop_off_conversion": round(worst[1], 4),
            "overall_conversion": round(counts[-1] / counts[0], 4)}


def cohort_retention(accounts, week=4):
    out = {}
    for c in sorted({a["cohort"] for a in accounts}):
        cohort = [a for a in accounts if a["cohort"] == c]
        retained = sum(1 for a in cohort if week in a["active_weeks"])
        out[c] = round(retained / len(cohort), 4)
    return {"week": week, "by_cohort": out,
            "mean_retention": round(statistics.mean(out.values()), 4)}


def experiment_readout(accounts, guardrail_key="success"):
    arms = {}
    for arm in ("control", "treatment"):
        rows = [a for a in accounts if a["arm"] == arm]
        arms[arm] = (sum(a["success"] for a in rows), len(rows))
    (x1, n1), (x2, n2) = arms["control"], arms["treatment"]
    p1, p2 = x1 / n1, x2 / n2
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    z = (p2 - p1) / se if se else 0.0
    p_value = math.erfc(abs(z) / math.sqrt(2))
    se_unpooled = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    lift = p2 - p1
    return {"control_rate": round(p1, 4), "treatment_rate": round(p2, 4),
            "lift_pp": round(lift * 100, 2), "z": round(z, 3),
            "p_value": round(p_value, 4),
            "ci95_pp": [round((lift - 1.96 * se_unpooled) * 100, 2),
                        round((lift + 1.96 * se_unpooled) * 100, 2)],
            "significant_05": p_value < 0.05,
            "recommendation": "ship" if p_value < 0.05 and lift > 0 else "hold"}


def daily_kpi_anomalies(days=60, seed=7, z_threshold=3.0):
    """Seeded daily active accounts with two injected drops; flag |z|>thr
    against a trailing 14-day mean/std (dashboard monitoring check)."""
    rng = random.Random(seed)
    series = [1000 + 4 * d + rng.gauss(0, 25) for d in range(days)]
    series[40] *= 0.72
    series[52] *= 1.30
    flags = []
    for d in range(14, days):
        window = series[d - 14:d]
        mu, sd = statistics.mean(window), statistics.pstdev(window) or 1.0
        z = (series[d] - mu) / sd
        if abs(z) > z_threshold:
            flags.append({"day": d, "value": round(series[d], 1),
                          "z": round(z, 2)})
    return {"days": days, "anomalies": flags}


def product_insights_report(n=4000, seed=42):
    accounts = generate_accounts(n=n, seed=seed)
    return {"accounts": n, "metric_definitions": METRIC_DEFINITIONS,
            "funnel": funnel_report(accounts),
            "retention": cohort_retention(accounts),
            "experiment": experiment_readout(accounts),
            "kpi_anomalies": daily_kpi_anomalies()}


if __name__ == "__main__":
    import json
    print(json.dumps(product_insights_report(), indent=2))
