"""Tests for the user-lifecycle module (cohort retention, LTV, CAC payback)."""

import numpy as np
import pandas as pd

from mmm_geo.lifecycle import (
    cac_payback,
    engagement_predictors,
    generate_lifecycle,
    ltv_by_cohort,
    ltv_curve,
    retention_curve,
)


def test_lifecycle_is_deterministic():
    a = generate_lifecycle()
    b = generate_lifecycle()
    pd.testing.assert_frame_equal(a, b)


def test_lifecycle_shape_and_week0_active():
    lc = generate_lifecycle(n_users=500, n_cohorts=4, n_weeks=10)
    assert len(lc) == 500 * 10
    assert set(lc["user_id"].unique()) == set(range(500))
    week0 = lc[lc["week"] == 0]
    assert week0["active"].mean() == 1.0
    # Every user belongs to one of the 4 cohorts.
    assert sorted(lc["cohort_week"].unique()) == [0, 1, 2, 3]


def test_retention_curve_falls_and_splits_by_activation():
    lc = generate_lifecycle()
    ret = retention_curve(lc)
    assert len(ret) == 26
    assert ret.iloc[0]["retention"] == 1.0
    vals = ret["retention"].to_numpy()
    assert all(b <= a for a, b in zip(vals, vals[1:]))
    # Activated users retain better at every week after week 0.
    assert all(ret["retention_activated"] >= ret["retention_not_activated"])
    assert ret.iloc[8]["retention_activated"] > 2 * ret.iloc[8][
        "retention_not_activated"]


def test_ltv_curve_rises_and_starts_at_arpu():
    lc = generate_lifecycle()
    curve = ltv_curve(lc)
    assert len(curve) == 26
    assert curve[0]["cumulative_ltv_per_user"] == 25.0
    vals = [c["cumulative_ltv_per_user"] for c in curve]
    assert all(b >= a for a, b in zip(vals, vals[1:]))
    assert vals[-1] > vals[11] > 0


def test_ltv_by_cohort_one_row_per_cohort():
    lc = generate_lifecycle()
    by_cohort = ltv_by_cohort(lc, horizon=12)
    assert len(by_cohort) == 8
    assert (by_cohort["ltv_week_12"] > 0).all()
    assert by_cohort["n_users"].sum() == 4000


def test_cac_payback_found_and_missing():
    lc = generate_lifecycle()
    curve = ltv_curve(lc)
    # Week-0 LTV is exactly the $25 ARPU, so a $25 CAC pays back in week 0.
    assert cac_payback(curve, 25.0) == 0
    assert cac_payback(curve, 100.0) is not None
    assert cac_payback(curve, 10 ** 9) is None


def test_engagement_predictors_activation_and_depth():
    lc = generate_lifecycle()
    pred = engagement_predictors(lc, at_week=8)
    assert pred["retention_activated"] > pred["retention_not_activated"]
    assert pred["retention_deep_week0"] > pred["retention_shallow_week0"]
    assert 0.0 < pred["retention_overall"] < 1.0


def test_revenue_only_on_active_weeks():
    lc = generate_lifecycle(n_users=200, n_weeks=6)
    assert (lc.loc[lc["active"] == 0, "revenue"] == 0).all()
    assert (lc.loc[lc["active"] == 1, "revenue"] > 0).all()
