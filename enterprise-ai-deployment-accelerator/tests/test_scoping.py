"""Tests for the Deployment Strategist value-scoping module."""

import pytest

from enterprise_ai_deployment.scoping import (
    PilotScope, build_prd, check_pilot_readiness, define_mvp,
    quantify_value,
)


def _scope(**overrides):
    base = dict(
        use_case="Support knowledge assistant",
        problem="Support staff answer the same policy questions by hand.",
        annual_hours_saved=4000,
        loaded_hourly_cost_usd=85.0,
        error_cost_avoided_usd=50000,
        deployment_cost_usd=120000,
        mvp_features=["Answer from policy docs", "Escalate ungrounded"],
        out_of_scope=["Contract summarisation"],
        success_criteria=[
            {"metric": "resolution rate", "target": 0.7, "unit": "share"},
            {"metric": "handle time cut", "target": 30, "unit": "%"},
        ],
        timeline_weeks=8,
        exec_sponsor="CIO",
        travel_pct=25.0,
    )
    base.update(overrides)
    return PilotScope(**base)


def test_value_math():
    value = quantify_value(_scope())
    # 4000h x $85 = $340,000 + $50,000 = $390,000 gross; net $270,000.
    assert value["gross_annual_value_usd"] == 390000.00
    assert value["net_annual_value_usd"] == 270000.00
    assert value["roi_multiple"] == 2.25
    # Payback: $120,000 / ($390,000 / 12) = 3.7 months.
    assert value["payback_months"] == 3.7


def test_value_rejects_negative_inputs():
    with pytest.raises(ValueError):
        quantify_value(_scope(annual_hours_saved=-10))


def test_mvp_requires_features_and_criteria():
    with pytest.raises(ValueError):
        define_mvp(_scope(mvp_features=[]))
    with pytest.raises(ValueError):
        define_mvp(_scope(success_criteria=[]))
    with pytest.raises(ValueError):
        define_mvp(_scope(success_criteria=[{"metric": "x"}]))


def test_mvp_shippable_only_with_out_of_scope():
    assert define_mvp(_scope())["shippable"] is True
    assert define_mvp(_scope(out_of_scope=[]))["shippable"] is False


def test_prd_covers_why_what_and_success():
    prd = build_prd(_scope(), quantify_value(_scope()))
    assert "# PRD: Support knowledge assistant" in prd
    assert "Gross annual value: $390,000.00" in prd
    assert "- Answer from policy docs" in prd
    assert "- Contract summarisation" in prd
    assert "resolution rate: 0.7 share" in prd
    assert "Executive sponsor: CIO" in prd


def test_readiness_passes_for_scoped_pilot():
    report = check_pilot_readiness(_scope())
    assert report["passed"] is True
    assert len(report["checks"]) == 5


def test_readiness_fails_without_sponsor_or_over_travel():
    assert check_pilot_readiness(_scope(exec_sponsor=""))["passed"] is False
    assert check_pilot_readiness(_scope(travel_pct=60))["passed"] is False
    assert check_pilot_readiness(
        _scope(timeline_weeks=20))["passed"] is False
