"""Paid-media budget pacing, payback curves and attribution-lag checks.

The Coinbase Marketing Insights Analyst work is budget-first: own the
quarterly paid-marketing budget model, track pacing weekly, reallocate
toward channels and geos that pay back, and fix measurement problems such
as attribution lag. This module adds that half to the MMM / attribution /
geo-experiment project, on the same seeded weekly panel:

- Quarterly budget: a flat quarterly plan per channel (mean weekly spend
  x 13 weeks) against actuals, with a pacing snapshot at any week.
- Payback curves: the marginal incremental sales from a $1k spend pulse,
  using the fitted MMM coefficient and the Hill saturation curve at the
  channel's current spend level, valued at an explicit $ per incremental
  sale; the payback week is the first week cumulative value covers the $1k.
- Attribution lag: platform-reported conversions arrive late versus the
  modelled conversions; the check estimates the lag by cross-correlation
  and flags weeks where reported and modelled diverge by more than 15%.

All data is synthetic and seeded. The $ value per incremental sale is an
explicit assumption, not a measured Coinbase figure.
"""

import numpy as np
import pandas as pd

from .data_gen import CHANNELS, TRUE_EC, geometric_adstock, hill

QUARTER_WEEKS = 13
PACE_FLAG_PCT = 0.10
LAG_FLAG_PCT = 0.15


def quarterly_budget(weekly, quarter_weeks=QUARTER_WEEKS):
    """Plan vs actual spend per channel per quarter.

    Plan is flat: each channel's mean weekly spend over the whole series
    times the quarter length. Returns one row per (quarter, channel) with
    planned / actual spend, variance and an OVER / UNDER / ON PLAN flag
    at +/-10%.
    """
    n_weeks = len(weekly)
    n_quarters = int(np.ceil(n_weeks / quarter_weeks))
    rows = []
    for q in range(n_quarters):
        q_weeks = weekly.iloc[q * quarter_weeks:(q + 1) * quarter_weeks]
        for ch in CHANNELS:
            planned = float(weekly[f"spend_{ch}"].mean() * len(q_weeks))
            actual = float(q_weeks[f"spend_{ch}"].sum())
            variance = actual - planned
            variance_pct = variance / planned if planned else 0.0
            if variance_pct > PACE_FLAG_PCT:
                status = "OVER"
            elif variance_pct < -PACE_FLAG_PCT:
                status = "UNDER"
            else:
                status = "ON PLAN"
            rows.append({
                "quarter": q + 1,
                "channel": ch,
                "planned_k": round(planned, 1),
                "actual_k": round(actual, 1),
                "variance_k": round(variance, 1),
                "variance_pct": round(float(variance_pct), 3),
                "status": status,
            })
    return pd.DataFrame(rows)


def pacing_snapshot(weekly, as_of_week, quarter_weeks=QUARTER_WEEKS):
    """Weekly pacing check for the quarter containing `as_of_week`.

    Expected spend-to-date is the flat plan pro-rated by elapsed weeks;
    projected quarter-end spend scales actual-to-date by the elapsed
    fraction. Returns one row per channel with pace ratio and projection.
    """
    q = as_of_week // quarter_weeks
    q_start = q * quarter_weeks
    elapsed = as_of_week - q_start + 1
    q_weeks = weekly.iloc[q_start:q_start + quarter_weeks]
    rows = []
    for ch in CHANNELS:
        planned_total = float(weekly[f"spend_{ch}"].mean() * len(q_weeks))
        expected_to_date = planned_total * elapsed / len(q_weeks)
        actual_to_date = float(
            weekly.iloc[q_start:as_of_week + 1][f"spend_{ch}"].sum())
        pace_ratio = actual_to_date / expected_to_date if expected_to_date else 0.0
        projected = actual_to_date / elapsed * len(q_weeks)
        proj_variance_pct = ((projected - planned_total) / planned_total
                             if planned_total else 0.0)
        if pace_ratio > 1 + PACE_FLAG_PCT:
            status = "AHEAD"
        elif pace_ratio < 1 - PACE_FLAG_PCT:
            status = "BEHIND"
        else:
            status = "ON TRACK"
        rows.append({
            "quarter": q + 1,
            "channel": ch,
            "week_in_quarter": elapsed,
            "planned_to_date_k": round(expected_to_date, 1),
            "actual_to_date_k": round(actual_to_date, 1),
            "pace_ratio": round(float(pace_ratio), 3),
            "projected_quarter_k": round(float(projected), 1),
            "projected_variance_pct": round(float(proj_variance_pct), 3),
            "status": status,
        })
    return pd.DataFrame(rows)


def payback_curve(coef_per_1k, ec, baseline_spend_k, theta=0.5,
                  value_per_sale=1500.0, weeks=12, pulse_k=1.0):
    """Marginal payback of a $1k spend pulse at the channel's spend level.

    The pulse adstocks (theta^t) and saturates through the Hill curve on
    top of the channel's steady-state adstocked baseline; each week's
    marginal sales are the fitted coefficient times the Hill lift the
    pulse adds. Returns the weekly curve and the first week cumulative
    value covers the pulse cost (None if it never does in the window).
    """
    baseline_eff = baseline_spend_k / (1.0 - theta)
    base_resp = hill(np.array([baseline_eff]), ec)[0] * ec
    pulse_cost = pulse_k * 1000.0
    curve = []
    cum_value = 0.0
    payback_week = None
    for t in range(weeks):
        pulse_eff = pulse_k * (theta ** t)
        resp = hill(np.array([baseline_eff + pulse_eff]), ec)[0] * ec
        marginal_sales = float(coef_per_1k * (resp - base_resp))
        cum_value += marginal_sales * value_per_sale
        if payback_week is None and cum_value >= pulse_cost:
            payback_week = t + 1  # weeks counted from 1
        curve.append({
            "week_after_spend": t + 1,
            "marginal_sales": round(marginal_sales, 4),
            "cumulative_value_usd": round(cum_value, 1),
        })
    return {"curve": curve, "payback_week": payback_week,
            "total_value_usd": round(cum_value, 1)}


def synthesize_reported(modeled, lag_weeks=2, noise_pct=0.05, seed=5):
    """Simulate platform-reported conversions arriving `lag_weeks` late.

    Reported week t carries the modelled value from t - lag, with small
    seeded noise; the first `lag_weeks` weeks repeat the first modelled
    value (no earlier history exists). This is the lag the check must
    detect, not a claim about any real platform.
    """
    rng = np.random.default_rng(seed)
    modeled = np.asarray(modeled, dtype=float)
    reported = np.empty_like(modeled)
    for t in range(len(modeled)):
        src = modeled[max(0, t - lag_weeks)]
        reported[t] = src * (1.0 + rng.normal(0.0, noise_pct))
    return reported


def attribution_lag_report(modeled, reported=None, max_lag=4,
                           flag_pct=LAG_FLAG_PCT):
    """Estimate reporting lag and flag weeks where reported diverges.

    Lag is estimated by cross-correlation over lags 0..max_lag. A week is
    flagged when reported / modelled is off by more than `flag_pct`.
    """
    modeled = np.asarray(modeled, dtype=float)
    if reported is None:
        reported = synthesize_reported(modeled)
    reported = np.asarray(reported, dtype=float)
    ratio = np.where(modeled > 0, reported / modeled, np.nan)
    # Cross-correlate first differences: on a trending series the raw
    # correlation is ~1 at every lag, so the lag is invisible. Differencing
    # removes the trend and exposes the shift.
    best_lag, best_corr = 0, -2.0
    for lag in range(max_lag + 1):
        if lag == 0:
            a, b = reported, modeled
        else:
            a, b = reported[lag:], modeled[:-lag]
        if len(a) < 3:
            continue
        da, db = np.diff(a), np.diff(b)
        corr = float(np.corrcoef(da, db)[0, 1])
        if corr > best_corr:
            best_lag, best_corr = lag, corr
    flagged = [int(i) for i, r in enumerate(ratio)
               if np.isfinite(r) and abs(r - 1.0) > flag_pct]
    gaps = np.abs(ratio - 1.0)
    return {
        "estimated_lag_weeks": best_lag,
        "lag_correlation": round(best_corr, 3),
        "mean_abs_gap_pct": round(float(np.nanmean(gaps)), 3),
        "n_flagged_weeks": len(flagged),
        "flagged_weeks": flagged,
        "weekly_ratio": [round(float(r), 3) if np.isfinite(r) else None
                         for r in ratio],
    }


def budget_pacing_summary_lines(budget, pacing, paybacks, lag):
    """Plain-language lines for the report, from the computed results."""
    lines = []
    lines.append("## Paid-media budget pacing & payback (added Dec 2, 2026)\\n")
    lines.append("Flat quarterly plan (mean weekly spend x 13 weeks) vs actuals; "
                 "pacing snapshot at the last week; payback of a $1k pulse at "
                 "$1,500 per incremental sale; attribution-lag check on modelled "
                 "vs platform-reported conversions.\\n")
    over = budget[budget["status"] == "OVER"]
    under = budget[budget["status"] == "UNDER"]
    lines.append(f"- Budget quarters: {len(budget)} channel-quarters, "
                 f"{len(over)} OVER plan by >10%, {len(under)} UNDER plan "
                 f"by >10%.")
    ahead = pacing[pacing["status"] == "AHEAD"]
    behind = pacing[pacing["status"] == "BEHIND"]
    lines.append(f"- Pacing at week {int(pacing['week_in_quarter'].iloc[0])} "
                 f"of quarter {int(pacing['quarter'].iloc[0])}: "
                 f"{len(ahead)} channels AHEAD of plan, {len(behind)} BEHIND.")
    for ch, pb in paybacks.items():
        wk = pb["payback_week"]
        lines.append(f"- Payback ({ch}): ${pb['total_value_usd']:,.0f} of value "
                     f"from a $1k pulse over 12 weeks; pays back in "
                     f"week {wk}." if wk else
                     f"- Payback ({ch}): ${pb['total_value_usd']:,.0f} of value "
                     f"from a $1k pulse over 12 weeks; does NOT pay back "
                     f"in 12 weeks.")
    lines.append(f"- Attribution lag: estimated lag "
                 f"{lag['estimated_lag_weeks']} weeks "
                 f"(r={lag['lag_correlation']}), mean absolute gap "
                 f"{lag['mean_abs_gap_pct']:.1%}, "
                 f"{lag['n_flagged_weeks']} weeks flagged (>15% divergence).")
    lines.append("")
    return lines
