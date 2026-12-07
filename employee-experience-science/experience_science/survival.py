"""Survival (time-to-attrition) analysis.

Answers the People Analytics question "how long do employees stay, and
which groups leave sooner?" with Kaplan-Meier survival curves and a
log-rank test — the survival method named in the job description,
alongside the segmentation, regression and time-series methods the
project already covers.

Time and event, stated plainly so the result is checkable: in this
synthetic workforce each employee's ``tenure_years`` is treated as the
time under observation and the ``attrition`` flag as the event. An
employee who left has their event at their tenure; an employee still
employed is right-censored at their tenure. That is the standard
textbook set-up for a cross-sectional synthetic roster, and it is the
only place the project turns a stock (tenure) into a duration — the
limitation is named in the report, not hidden.

All statistics are standard library only. The log-rank p-value uses the
chi-square survival function built on the regularised incomplete gamma
function already in ``stats``.
"""

import math

from .stats import _gammainc_reg

SEGMENTS = [
    ("Night shift vs Day shift", lambda r: r["shift"] == "Night", lambda r: r["shift"] == "Day"),
    ("Overtime >10h vs <=10h", lambda r: r["overtime_hours_week"] > 10, lambda r: r["overtime_hours_week"] <= 10),
    ("New manager (<1y) vs experienced", lambda r: r["manager_tenure_years"] < 1.0, lambda r: r["manager_tenure_years"] >= 1.0),
]


def kaplan_meier(times_events):
    """Kaplan-Meier curve for [(time, event)] with event 1 / censored 0.

    Returns a list of (time, survival) points starting at (0.0, 1.0),
    one point per distinct event time. Survival never increases.
    """
    events = sorted(t for t, e in times_events if e == 1)
    points = [(0.0, 1.0)]
    survival = 1.0
    for t in sorted(set(events)):
        at_risk = sum(1 for time, _ in times_events if time >= t)
        died = sum(1 for time, e in times_events if time == t and e == 1)
        if at_risk > 0 and died > 0:
            survival *= 1.0 - died / at_risk
        points.append((t, survival))
    return points


def survival_at(points, t):
    """Survival probability at time t (last curve value at or before t)."""
    value = 1.0
    for time, s in points:
        if time <= t:
            value = s
        else:
            break
    return value


def median_survival(points):
    """First time survival drops to 0.5 or below; None if never reached."""
    for time, s in points:
        if time > 0.0 and s <= 0.5:
            return time
    return None


def _chi_square_sf(x, dof):
    """Survival function of the chi-square distribution (upper tail)."""
    if x <= 0:
        return 1.0
    return 1.0 - _gammainc_reg(dof / 2.0, x / 2.0)


def log_rank(group_a, group_b):
    """Two-sample log-rank test on [(time, event)] lists.

    Returns (chi2_statistic, p_value) with 1 degree of freedom.
    """
    all_times = sorted({t for t, e in group_a + group_b if e == 1})
    observed_a = 0.0
    expected_a = 0.0
    variance = 0.0
    for t in all_times:
        n_a = sum(1 for time, _ in group_a if time >= t)
        n_b = sum(1 for time, _ in group_b if time >= t)
        n = n_a + n_b
        d_a = sum(1 for time, e in group_a if time == t and e == 1)
        d_b = sum(1 for time, e in group_b if time == t and e == 1)
        d = d_a + d_b
        if n == 0 or d == 0:
            continue
        observed_a += d_a
        expected_a += d * n_a / n
        if n > 1:
            variance += (n_a * n_b * d * (n - d)) / (n * n * (n - 1))
    if variance <= 0:
        return 0.0, 1.0
    z = (observed_a - expected_a) / math.sqrt(variance)
    chi2 = z * z
    return chi2, _chi_square_sf(chi2, 1)


def survival_by_segment(rows):
    """Kaplan-Meier + log-rank for each pre-registered segment pair."""
    results = []
    for name, in_group, out_group in SEGMENTS:
        a = [(r["tenure_years"], r["attrition"]) for r in rows if in_group(r)]
        b = [(r["tenure_years"], r["attrition"]) for r in rows if out_group(r)]
        curve_a = kaplan_meier(a)
        curve_b = kaplan_meier(b)
        chi2, p = log_rank(a, b)
        results.append({
            "segment": name,
            "n_in": len(a), "n_out": len(b),
            "events_in": sum(e for _, e in a), "events_out": sum(e for _, e in b),
            "retention_1y_in": round(survival_at(curve_a, 1.0), 3),
            "retention_1y_out": round(survival_at(curve_b, 1.0), 3),
            "median_in": median_survival(curve_a),
            "median_out": median_survival(curve_b),
            "logrank_chi2": round(chi2, 3), "logrank_p": p,
        })
    return results


def summarize(results):
    """Plain-language lines for the report, one per segment."""
    lines = []
    for r in results:
        med_in = f"{r['median_in']:.1f} yrs" if r["median_in"] is not None else "not reached in window"
        med_out = f"{r['median_out']:.1f} yrs" if r["median_out"] is not None else "not reached in window"
        verdict = "significant" if r["logrank_p"] < 0.05 else "not significant"
        lines.append(
            f"{r['segment']}: 1-year retention {r['retention_1y_in']:.1%} vs "
            f"{r['retention_1y_out']:.1%} ({r['events_in']}/{r['n_in']} vs "
            f"{r['events_out']}/{r['n_out']} left); median stay {med_in} vs {med_out}; "
            f"log-rank chi2={r['logrank_chi2']}, p={r['logrank_p']:.4f} ({verdict})."
        )
    return lines
