"""Tests for the SEO analytics module (eBay R0076343 addition).

Ground truth is planted: +12% relative CTR on treated page groups from
the change day, and a shared -8% impression shock (algorithm update)
hitting treated and control alike a week later.
"""

import numpy as np
import pytest

from exp_platform.seo_analytics import (
    decompose_click_change,
    forecast_baseline,
    generate_seo_panel,
    seo_analytics_report,
    seo_did_estimate,
    seo_metrics,
)


@pytest.fixture(scope="module")
def panel():
    return generate_seo_panel(seed=7)


def test_panel_shape_and_arms(panel):
    assert panel["impressions"].shape == (60, 70)
    assert panel["treated"].sum() == 30
    assert (panel["clicks"] <= panel["impressions"]).all()
    assert (panel["orders"] <= panel["clicks"]).all()


def test_metrics_ctr_is_clicks_over_impressions(panel):
    m = seo_metrics(panel, panel["treated"], slice(0, 42))
    assert m["ctr"] == pytest.approx(m["clicks"] / m["impressions"])
    assert 0 < m["click_to_order_rate"] < 0.2
    assert m["mean_position_impression_weighted"] >= 1.0


def test_decomposition_sums_exactly(panel):
    pre = seo_metrics(panel, panel["treated"], slice(0, 42))
    post = seo_metrics(panel, panel["treated"], slice(42, None))
    d = decompose_click_change(pre, post)
    assert d["check_sum"] == pytest.approx(d["click_change"], rel=1e-9)
    # Treated CTR effect is positive (planted lift); impressions effect
    # carries the shared algorithm shock.
    assert d["ctr_effect"] > 0


def test_control_ctr_effect_near_zero(panel):
    pre = seo_metrics(panel, ~panel["treated"], slice(0, 42))
    post = seo_metrics(panel, ~panel["treated"], slice(42, None))
    d = decompose_click_change(pre, post)
    assert abs(d["ctr_effect"]) < abs(d["impressions_effect"])
    assert d["dominant_driver"] == "impressions"


def test_did_recovers_planted_lift_net_of_algo_shock(panel):
    did = seo_did_estimate(panel)
    # Planted +12% CTR; log-click DiD should land near it and be clear.
    assert 6.0 < did["estimate_pct"] < 18.0
    assert did["p_value"] < 0.05
    lo, hi = did["ci_95_pct"]
    assert lo < did["estimate_pct"] < hi
    # Control arm shows the algorithm shock (negative), treated less so.
    assert did["control_change_pct"] < 0
    assert did["treated_change_pct"] > did["control_change_pct"]


def test_forecast_baseline_reasonable(panel):
    f = forecast_baseline(panel, panel["treated"])
    assert f["forecast_post_clicks"] > 0
    assert f["pre_period_mape_pct"] < 15.0
    assert np.isfinite(f["actual_vs_forecast_pct"])


def test_report_recommends_ship():
    r = seo_analytics_report(seed=7)
    assert r["recommendation"] == "SHIP"
    assert r["planted_ctr_lift_pct"] == 12.0
    assert r["did"]["estimate_pct"] > 0
