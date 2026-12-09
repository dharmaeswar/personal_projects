"""End-to-end user-lifecycle analysis: cohort retention, LTV and CAC payback.

The Notion Data Scientist, Growth Marketing work is lifecycle-first: model
the end-to-end user journey, find where users drop off, and learn which
behaviours predict long-term engagement, expansion and monetisation. This
module adds that half to the MMM / attribution / geo-experiment project,
on the same seeded synthetic B2B SaaS base:

- generate_lifecycle: synthetic users in weekly signup cohorts. Each user
  either activates in week 0 or not; weekly activity then follows a
  survival process whose weekly churn hazard is much lower for activated
  users, so activation is the behaviour that predicts retention. Active
  weeks earn revenue: base ARPU that grows with tenure (expansion).
- retention_curve: share of each cohort still active by weeks since
  signup, overall and split by activation.
- ltv_by_cohort: cumulative revenue per acquired user by horizon week.
- cac_payback: first week cumulative LTV covers a given CAC, or None.
- engagement_predictors: week-8 retention by activation and by first-week
  depth (active 4+ days in week 0) — the behaviours that predict
  long-term engagement.

All data is synthetic and seeded. ARPU, expansion and hazard rates are
explicit assumptions, not measured figures from any real company.
"""

import numpy as np
import pandas as pd

N_WEEKS = 26
ARPU = 25.0
EXPANSION = 0.02
ACTIVATION_RATE = 0.55
HAZARD_ACTIVATED = 0.08
HAZARD_NOT_ACTIVATED = 0.28


def generate_lifecycle(n_users=4000, n_cohorts=8, n_weeks=N_WEEKS,
                       seed=7, arpu=ARPU, expansion=EXPANSION):
    """Seeded synthetic user-level lifecycle panel (long format).

    One row per (user, week since signup). Week 0 is always active: every
    signed-up user shows up at least once. Weeks active follow a geometric
    survival draw whose hazard depends on activation.
    """
    rng = np.random.default_rng(seed)
    cohort_week = rng.integers(0, n_cohorts, size=n_users)
    activated = rng.random(n_users) < ACTIVATION_RATE
    hazard = np.where(activated, HAZARD_ACTIVATED, HAZARD_NOT_ACTIVATED)
    weeks_active = np.minimum(rng.geometric(hazard), n_weeks)
    # First-week depth: activated users use the product on more days.
    days_week0 = np.where(
        activated,
        rng.integers(1, 8, size=n_users),
        rng.integers(1, 3, size=n_users),
    )
    deep_week0 = days_week0 >= 4

    weeks = np.arange(n_weeks)
    active = (weeks[None, :] < weeks_active[:, None]).astype(int)
    revenue = active * arpu * (1.0 + expansion * weeks[None, :])

    frame = pd.DataFrame({
        "user_id": np.repeat(np.arange(n_users), n_weeks),
        "cohort_week": np.repeat(cohort_week, n_weeks),
        "week": np.tile(weeks, n_users),
        "activated": np.repeat(activated, n_weeks),
        "deep_week0": np.repeat(deep_week0, n_weeks),
        "active": active.ravel(),
        "revenue": revenue.ravel(),
    })
    return frame


def retention_curve(lifecycle):
    """Retention by weeks since signup, overall and split by activation."""
    rows = []
    for week, grp in lifecycle.groupby("week"):
        rows.append({
            "week": int(week),
            "retention": round(float(grp["active"].mean()), 4),
            "retention_activated": round(
                float(grp.loc[grp["activated"], "active"].mean()), 4),
            "retention_not_activated": round(
                float(grp.loc[~grp["activated"], "active"].mean()), 4),
        })
    return pd.DataFrame(rows)


def ltv_curve(lifecycle, horizon=N_WEEKS):
    """Cumulative revenue per acquired user by week since signup."""
    sub = lifecycle[lifecycle["week"] < horizon]
    per_user = sub.groupby(["user_id", "week"])["revenue"].sum()
    cum = per_user.groupby(level="week").mean().cumsum()
    return [{"week": int(w), "cumulative_ltv_per_user": round(float(v), 2)}
            for w, v in cum.items()]


def ltv_by_cohort(lifecycle, horizon=12):
    """Cumulative revenue per acquired user at the horizon, per cohort."""
    sub = lifecycle[lifecycle["week"] < horizon]
    rows = []
    for cohort, grp in sub.groupby("cohort_week"):
        n_users = grp["user_id"].nunique()
        ltv = float(grp["revenue"].sum() / n_users)
        rows.append({
            "cohort_week": int(cohort),
            "n_users": int(n_users),
            "ltv_week_12": round(ltv, 2),
        })
    return pd.DataFrame(rows)


def cac_payback(ltv_series, cac):
    """First week cumulative LTV per user covers CAC, or None."""
    for row in ltv_series:
        if row["cumulative_ltv_per_user"] >= cac:
            return int(row["week"])
    return None


def engagement_predictors(lifecycle, at_week=8):
    """Week-8 retention split by the behaviours that should predict it."""
    grp = lifecycle[lifecycle["week"] == at_week]
    return {
        "at_week": int(at_week),
        "retention_overall": round(float(grp["active"].mean()), 4),
        "retention_activated": round(
            float(grp.loc[grp["activated"], "active"].mean()), 4),
        "retention_not_activated": round(
            float(grp.loc[~grp["activated"], "active"].mean()), 4),
        "retention_deep_week0": round(
            float(grp.loc[grp["deep_week0"], "active"].mean()), 4),
        "retention_shallow_week0": round(
            float(grp.loc[~grp["deep_week0"], "active"].mean()), 4),
    }


def lifecycle_summary_lines(retention, ltv, predictors, cac):
    """Report lines for the lifecycle section."""
    payback = cac_payback(ltv, cac)
    lines = []
    lines.append("## User lifecycle: cohort retention, LTV and CAC payback\n")
    lines.append("Seeded synthetic users in weekly signup cohorts. Week 0 is "
                 "active for every user; later weeks follow a survival "
                 "process whose churn hazard is lower for users who "
                 "activated in week 0.")
    lines.append(f"- Week-8 retention: {predictors['retention_overall']:.1%} "
                 f"overall — {predictors['retention_activated']:.1%} for "
                 f"activated users vs "
                 f"{predictors['retention_not_activated']:.1%} for users "
                 f"who never activated.")
    lines.append(f"- First-week depth predicts retention too: users active "
                 f"4+ days in week 0 retain at "
                 f"{predictors['retention_deep_week0']:.1%} by week 8 vs "
                 f"{predictors['retention_shallow_week0']:.1%} for "
                 f"shallow week-0 users — activation and early depth are "
                 f"the behaviours that predict long-term engagement.")
    lines.append(f"- 12-week LTV per acquired user: "
                 f"${ltv[11]['cumulative_ltv_per_user']:.2f}; 26-week LTV: "
                 f"${ltv[-1]['cumulative_ltv_per_user']:.2f}.")
    if payback is None:
        lines.append(f"- At a CAC of ${cac:.0f}, cumulative LTV never covers "
                     f"acquisition cost inside the 26-week window — the "
                     f"payback case fails and the channel mix needs work.")
    else:
        lines.append(f"- CAC payback: cumulative LTV covers a ${cac:.0f} CAC "
                     f"in week {payback} — inside the 26-week window.")
    lines.append("")
    return lines
