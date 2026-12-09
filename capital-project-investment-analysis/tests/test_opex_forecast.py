"""Tests for the opex budget/forecast module."""

import pytest

from investment_analysis.opex_forecast import (
    OrgOpex, build_opex_summary, demo_orgs, forecast_quality_checks,
    linear_trend_forecast, mape, moving_average, variance, ytd)


def test_variance_dollars_and_pct():
    v = variance(110.0, 100.0)
    assert v["dollars"] == pytest.approx(10.0)
    assert v["pct"] == pytest.approx(0.10)


def test_variance_zero_budget_pct_undefined():
    assert variance(50.0, 0.0)["pct"] is None


def test_org_rejects_mismatched_series():
    with pytest.raises(ValueError):
        OrgOpex(org="X", actuals=(1.0, 2.0), budget=(1.0,),
                prior_forecast=())


def test_org_rejects_negative_actuals():
    with pytest.raises(ValueError):
        OrgOpex(org="X", actuals=(10.0, -1.0), budget=(10.0, 10.0))


def test_ytd_totals():
    org = OrgOpex(org="X", actuals=(100.0, 110.0),
                  budget=(100.0, 100.0))
    totals = ytd(org)
    assert totals["actual"] == pytest.approx(210.0)
    assert totals["budget"] == pytest.approx(200.0)
    assert totals["dollars"] == pytest.approx(10.0)
    assert totals["pct"] == pytest.approx(0.05)


def test_trend_forecast_extends_linear_series():
    # Perfectly linear: +10 a month -> next months continue the line.
    assert linear_trend_forecast([100.0, 110.0, 120.0], 2) == pytest.approx(
        [130.0, 140.0])


def test_trend_forecast_needs_two_points():
    with pytest.raises(ValueError):
        linear_trend_forecast([100.0], 1)


def test_moving_average_last_window():
    assert moving_average([10.0, 20.0, 30.0, 40.0], window=3) == pytest.approx(
        30.0)


def test_mape_exact_forecast_is_zero():
    assert mape([100.0, 200.0], [100.0, 200.0]) == pytest.approx(0.0)


def test_mape_known_error():
    assert mape([100.0, 100.0], [110.0, 90.0]) == pytest.approx(0.10)


def test_mape_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        mape([100.0], [100.0, 100.0])


def test_qc_flags_large_variance_month():
    org = OrgOpex(org="X", months=("Jan", "Feb"), actuals=(100.0, 150.0),
                  budget=(100.0, 100.0))
    flags = forecast_quality_checks(org)
    assert len(flags) == 1
    assert "Feb" in flags[0] and "50.0%" in flags[0]


def test_qc_flags_bad_prior_forecast():
    org = OrgOpex(org="X", actuals=(100.0, 100.0),
                  budget=(100.0, 100.0),
                  prior_forecast=(50.0, 50.0))
    flags = forecast_quality_checks(org)
    assert any("MAPE" in f for f in flags)


def test_qc_clean_org_has_no_flags():
    org = OrgOpex(org="X", actuals=(100.0, 101.0),
                  budget=(100.0, 100.0),
                  prior_forecast=(100.0, 100.0))
    assert forecast_quality_checks(org) == []


def test_demo_summary_totals_add_up():
    summary = build_opex_summary(demo_orgs(), forecast_months=3)
    total = summary["total"]
    assert total["ytd_actual"] == pytest.approx(
        sum(r["ytd_actual"] for r in summary["orgs"]))
    assert total["full_year_forecast"] == pytest.approx(
        sum(r["full_year_forecast"] for r in summary["orgs"]))
    # People & Workplace runs over budget; Finance runs under.
    by_org = {r["org"]: r for r in summary["orgs"]}
    assert by_org["People & Workplace"]["ytd_variance"] > 0
    assert by_org["Finance"]["ytd_variance"] < 0
    # Legal's lumpy May (241 vs 185 budget) must raise a QC flag.
    assert any("May" in f for f in by_org["Legal"]["qc_flags"])


def test_demo_forecast_is_above_run_rate_for_growing_org():
    summary = build_opex_summary(demo_orgs(), forecast_months=3)
    pw = next(r for r in summary["orgs"]
              if r["org"] == "People & Workplace")
    assert pw["forecast_next_months"][0] > pw["run_rate_3mo"]
