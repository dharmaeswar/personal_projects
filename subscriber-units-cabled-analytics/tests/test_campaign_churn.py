"""Tests for uc_analytics.campaign_churn (Verizon R-1102758 update)."""

import pytest

from uc_analytics.campaign_churn import (
    ab_test_roi,
    churn_risk_segments,
    executive_summary,
    semantic_model,
    validate_dashboard_spec,
)


def test_ab_test_clear_lift_scales():
    out = ab_test_roi(
        {"exposed": 10000, "converted": 800, "spend": 0.0},
        {"exposed": 10000, "converted": 1000, "spend": 20000.0},
        cost_per_retained=300.0)
    assert out["control_rate"] == 0.08
    assert out["treatment_rate"] == 0.10
    assert out["lift_pp"] == 2.0
    assert out["significant_95"] is True
    assert out["incremental_conversions"] == 200.0
    assert out["cost_of_retention"] == 100.0  # 20000 / 200
    assert out["roi"] == 2.0  # (200*300 - 20000) / 20000
    assert out["recommendation"] == "scale"


def test_ab_test_no_lift_keeps_testing_and_cor_none():
    out = ab_test_roi(
        {"exposed": 1000, "converted": 100, "spend": 0.0},
        {"exposed": 1000, "converted": 100, "spend": 5000.0},
        cost_per_retained=300.0)
    assert out["incremental_conversions"] == 0.0
    assert out["cost_of_retention"] is None
    assert out["recommendation"] == "keep_testing"


def test_ab_test_invalid_arm_rejected():
    with pytest.raises(ValueError):
        ab_test_roi({"exposed": 0, "converted": 0, "spend": 0.0},
                    {"exposed": 10, "converted": 1, "spend": 1.0}, 100.0)


def test_churn_segments_ordered_by_revenue_at_risk():
    customers = [
        {"tenure_months": 3, "monthly_revenue": 120.0,
         "support_contacts_90d": 4, "usage_trend_pct": -30.0},
        {"tenure_months": 2, "monthly_revenue": 80.0,
         "support_contacts_90d": 3, "usage_trend_pct": -25.0},
        {"tenure_months": 36, "monthly_revenue": 90.0,
         "support_contacts_90d": 0, "usage_trend_pct": 5.0},
    ]
    segments = churn_risk_segments(customers)
    assert segments[0]["segment"] == "high"
    assert segments[0]["customers"] == 2
    assert segments[0]["monthly_revenue_at_risk"] == 200.0
    assert segments[-1]["segment"] == "low"


def test_semantic_model_has_governed_measures():
    model = semantic_model()
    assert "conversion_rate" in model["measures"]
    assert "cost_of_retention" in model["measures"]
    assert model["dimensions"]["product"]["values"] == ["Fios", "FWA"]


def test_dashboard_spec_valid_and_invalid():
    good = {"title": "Retention executive dashboard", "tiles": [
        {"name": "Conversion by market", "dimensions": ["market", "product"],
         "measures": ["conversion_rate", "cost_of_retention"],
         "visualization": "bar"},
        {"name": "Churn trend", "dimensions": ["event_date"],
         "measures": ["churn_rate"], "visualization": "line"},
    ]}
    assert validate_dashboard_spec(good) == []
    bad = {"title": "", "tiles": [
        {"name": "Broken", "dimensions": ["nope"],
         "measures": ["also_nope"], "visualization": "pie3d"}]}
    problems = validate_dashboard_spec(bad)
    assert any("title" in p for p in problems)
    assert any("unknown dimension nope" in p for p in problems)
    assert any("unknown measure also_nope" in p for p in problems)
    assert any("unknown visualization" in p for p in problems)


def test_executive_summary_mentions_decision():
    ab = ab_test_roi(
        {"exposed": 10000, "converted": 800, "spend": 0.0},
        {"exposed": 10000, "converted": 1000, "spend": 20000.0}, 300.0)
    segments = churn_risk_segments([
        {"tenure_months": 3, "monthly_revenue": 120.0,
         "support_contacts_90d": 4, "usage_trend_pct": -30.0}])
    text = executive_summary(ab, segments)
    assert "recommendation: scale" in text
    assert "cost of retention: 100.0" in text
    assert "high" in text
