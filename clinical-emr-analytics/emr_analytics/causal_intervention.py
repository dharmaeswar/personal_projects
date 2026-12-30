"""Synthetic healthcare intervention analysis (Cohere Health DS, Dec 30 2026).

Difference-in-differences, pre-trend check, and trend slope over synthetic
member-month aggregates. No real claims/EHR data; demo only, not healthcare
employment experience and not production causal inference.
"""
import math, statistics

def did(treated_pre, treated_post, control_pre, control_post):
    for s in (treated_pre, treated_post, control_pre, control_post):
        if len(s) < 2: raise ValueError("need >=2 obs per cell")
    est = (statistics.mean(treated_post)-statistics.mean(treated_pre)) - (statistics.mean(control_post)-statistics.mean(control_pre))
    # Welch-style SE on the four independent cell means
    var = sum(statistics.variance(s)/len(s) for s in (treated_pre,treated_post,control_pre,control_post))
    se = math.sqrt(var)
    return {"estimate": est, "se": se, "ci95": (est-1.96*se, est+1.96*se),
            "significant": abs(est) > 1.96*se if se else False}

def trend_slope(values):
    if len(values) < 2: raise ValueError("need >=2 points")
    n=len(values); xs=list(range(n)); mx=statistics.mean(xs); my=statistics.mean(values)
    den=sum((x-mx)**2 for x in xs)
    return sum((x-mx)*(y-my) for x,y in zip(xs,values))/den if den else 0.0

def pre_trend_ok(treated_pre_series, control_pre_series, tol=0.5):
    return abs(trend_slope(treated_pre_series)-trend_slope(control_pre_series)) <= tol

def intervention_report(treated_pre, treated_post, control_pre, control_post,
                        treated_pre_series=None, control_pre_series=None):
    r = did(treated_pre, treated_post, control_pre, control_post)
    r["pre_trend_ok"] = (pre_trend_ok(treated_pre_series, control_pre_series)
                         if treated_pre_series and control_pre_series else None)
    r["narrative"] = (f"Synthetic DiD estimate {r['estimate']:.2f} "
                      f"(95% CI {r['ci95'][0]:.2f} to {r['ci95'][1]:.2f}); "
                      "interpret only with parallel-trends and no-confounding checks.")
    return r
