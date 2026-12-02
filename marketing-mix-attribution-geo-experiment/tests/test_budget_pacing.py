"""Tests for the budget pacing, payback and attribution-lag module."""

import numpy as np

from mmm_geo.budget_pacing import (
    attribution_lag_report,
    pacing_snapshot,
    payback_curve,
    quarterly_budget,
    synthesize_reported,
)
from mmm_geo.data_gen import CHANNELS, generate_weekly
from mmm_geo.mmm import fit_mmm


def test_quarterly_budget_shape_and_math():
    weekly = generate_weekly()
    budget = quarterly_budget(weekly)
    assert len(budget) == 8 * len(CHANNELS)  # 104 weeks / 13
    assert set(budget["quarter"]) == set(range(1, 9))
    row = budget[(budget["quarter"] == 1)
                 & (budget["channel"] == "paid_search")].iloc[0]
    assert row["planned_k"] > 0 and row["actual_k"] > 0
    assert abs(row["variance_pct"]
               - (row["actual_k"] - row["planned_k"]) / row["planned_k"]) < 0.01
    assert row["status"] in ("OVER", "UNDER", "ON PLAN")


def test_quarterly_budget_totals_reconcile():
    weekly = generate_weekly()
    budget = quarterly_budget(weekly)
    for ch in CHANNELS:
        actual = budget[budget["channel"] == ch]["actual_k"].sum()
        assert abs(actual - weekly[f"spend_{ch}"].sum()) < 5.0


def test_pacing_snapshot_mid_quarter():
    weekly = generate_weekly()
    snap = pacing_snapshot(weekly, as_of_week=5)  # week 6 of quarter 1
    assert len(snap) == len(CHANNELS)
    assert (snap["week_in_quarter"] == 6).all()
    assert (snap["quarter"] == 1).all()
    row = snap[snap["channel"] == "paid_search"].iloc[0]
    # Expected-to-date is the flat plan (mean weekly spend x 13) pro-rated
    # by 6/13, i.e. the channel's mean weekly spend x 6 weeks.
    expected = float(weekly["spend_paid_search"].mean() * 6)
    assert abs(row["planned_to_date_k"] - expected) < 0.1
    assert row["status"] in ("AHEAD", "BEHIND", "ON TRACK")


def test_pacing_snapshot_at_quarter_end_matches_actual():
    weekly = generate_weekly()
    snap = pacing_snapshot(weekly, as_of_week=12)  # last week of quarter 1
    row = snap[snap["channel"] == "email"].iloc[0]
    assert abs(row["projected_quarter_k"] - row["actual_to_date_k"]) < 0.1
    assert abs(row["pace_ratio"] - 1.0) < 0.5


def test_payback_curve_pays_back_for_strong_channel():
    # Email: highest fitted coefficient, low saturation point.
    result = fit_mmm(generate_weekly())
    coef = {r["channel"]: r["coef_per_1k"] for r in result["channels"]}
    pb = payback_curve(coef["email"], ec=25.0, baseline_spend_k=18.0)
    assert pb["payback_week"] is not None
    assert 1 <= pb["payback_week"] <= 12
    curve = pb["curve"]
    assert len(curve) == 12
    vals = [c["cumulative_value_usd"] for c in curve]
    assert all(b >= a for a, b in zip(vals, vals[1:]))
    assert vals[-1] == pb["total_value_usd"]


def test_payback_curve_no_payback_at_low_value():
    pb = payback_curve(1.0, ec=55.0, baseline_spend_k=45.0,
                       value_per_sale=10.0)
    assert pb["payback_week"] is None
    assert pb["total_value_usd"] < 1000.0


def test_payback_marginal_sales_decay_over_time():
    pb = payback_curve(2.5, ec=25.0, baseline_spend_k=18.0)
    sales = [c["marginal_sales"] for c in pb["curve"]]
    assert sales[0] > sales[-1] > 0


def test_attribution_lag_detects_synthetic_lag():
    # A straight line has zero-variance first differences, so use the real
    # weekly panel (seasonality + noise) as the modelled series.
    modeled = generate_weekly()["sales"].to_numpy()
    reported = synthesize_reported(modeled, lag_weeks=2, seed=5)
    lag = attribution_lag_report(modeled, reported)
    assert lag["estimated_lag_weeks"] == 2
    # First differences of weekly sales are noisy, so the correlation is
    # modest — but lag 2 is the clear argmax (other lags are near zero).
    assert lag["lag_correlation"] > 0.4
    assert lag["n_flagged_weeks"] >= 0
    assert len(lag["weekly_ratio"]) == 104


def test_attribution_lag_no_flag_when_series_match():
    modeled = np.linspace(100.0, 200.0, 52)
    lag = attribution_lag_report(modeled, reported=modeled.copy())
    assert lag["estimated_lag_weeks"] == 0
    assert lag["mean_abs_gap_pct"] == 0.0
    assert lag["n_flagged_weeks"] == 0
