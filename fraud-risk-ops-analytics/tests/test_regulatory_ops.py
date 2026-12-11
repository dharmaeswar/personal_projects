"""Tests for marketplace regulatory-operations analytics module.

Small hand-computed cases first; seeded-generation checks after.
"""
from datetime import date, timedelta

import pytest

from fraud_ops.regulatory_ops import (
    RegCase,
    backtest_forecast,
    capacity_plan,
    daily_volumes,
    forecast_volumes,
    generate_cases,
    metric_definitions,
    queue_metrics,
    regulatory_report,
    sql_metrics,
)

D = date(2026, 11, 2)  # a Monday


def _case(cid, queue="financial_crimes", opened=D, outcome="confirmed",
          hours=10.0, reviewer="rev-01"):
    return RegCase(cid, queue, "rule_alert", opened, outcome,
                   None if outcome == "pending" else hours, reviewer)


def test_generation_is_seeded_and_labelled():
    a, b = generate_cases(days=14), generate_cases(days=14)
    assert a == b and len(a) > 0
    assert {c.queue for c in a} == {
        "seller_verification", "financial_crimes", "sanctions_screening"}
    assert all((c.hours_to_resolve is None) == (c.outcome == "pending")
               for c in a)


def test_daily_volumes_grain():
    cases = [_case("1"), _case("2"), _case("3", queue="seller_verification"),
             _case("4", opened=D + timedelta(days=1))]
    rows = daily_volumes(cases)
    assert {"date": D.isoformat(), "queue": "financial_crimes",
            "cases": 2} in rows
    assert sum(r["cases"] for r in rows) == 4


def test_queue_metrics_alert_quality_excludes_pending():
    cases = [_case("1", outcome="confirmed", hours=4.0),
             _case("2", outcome="cleared", hours=8.0),
             _case("3", outcome="cleared", hours=12.0),
             _case("4", outcome="pending")]
    (row,) = queue_metrics(cases)
    assert row["cases"] == 4 and row["resolved"] == 3 and row["pending"] == 1
    assert row["alert_quality_confirmed_rate"] == round(1 / 3, 4)
    assert row["median_hours_to_resolve"] == 8.0
    assert row["outcome_mix"]["pending"] == 0.25


def test_queue_metrics_throughput_per_reviewer_day():
    cases = [_case(str(i), reviewer=f"rev-{i % 2:02d}") for i in range(6)]
    (row,) = queue_metrics(cases)
    assert row["throughput_per_reviewer_day"] == 3.0  # 6 resolved / 2 rev-days


def _flat_series(days=28, per_day=10):
    return [_case(f"{d}-{i}", opened=D + timedelta(days=d))
            for d in range(days) for i in range(per_day)]


def test_forecast_flat_series_is_flat():
    rows = forecast_volumes(_flat_series(), horizon=7)
    assert len(rows) == 7
    assert all(r["forecast_cases"] == 10.0 for r in rows)
    assert all(r["trend_factor"] == 1.0 for r in rows)


def test_forecast_trend_is_clipped():
    # 10/day for 14 days, then 40/day: raw trend 4.0 must clip to 1.25.
    cases = _flat_series(14, 10) + [
        _case(f"x{d}-{i}", opened=D + timedelta(days=14 + d))
        for d in range(14) for i in range(40)]
    rows = forecast_volumes(cases, horizon=1)
    assert rows[0]["trend_factor"] == 1.25


def test_forecast_empty_input():
    assert forecast_volumes([]) == []
    assert backtest_forecast([])["mape_by_queue"] == {}


def test_backtest_flat_series_has_zero_mape():
    result = backtest_forecast(_flat_series(42, 10), holdout_days=14)
    assert result["mape_by_queue"]["financial_crimes"] == 0.0


def test_capacity_plan_gap_and_backlog():
    forecast = [{"date": "2026-12-01", "queue": "financial_crimes",
                 "forecast_cases": 50.0},
                {"date": "2026-12-02", "queue": "financial_crimes",
                 "forecast_cases": 50.0}]
    rows = capacity_plan(forecast, cases_per_reviewer_day=20.0,
                         current_reviewers={"financial_crimes": 2})
    assert rows[0]["required_reviewers"] == 3   # ceil(50/20)
    assert rows[0]["reviewer_gap"] == 1
    assert rows[0]["projected_backlog_cases"] == 10.0   # 50 - 2*20
    assert rows[1]["projected_backlog_cases"] == 20.0   # accumulates


def test_capacity_plan_rejects_bad_rate():
    with pytest.raises(ValueError):
        capacity_plan([], cases_per_reviewer_day=0, current_reviewers={})


def test_sql_metrics_match_python_metrics():
    cases = generate_cases(days=21)
    sql = sql_metrics(cases)
    for row in queue_metrics(cases):
        match = next(r for r in sql["alert_quality_sql"]
                     if r["queue"] == row["queue"])
        assert match["resolved"] == row["resolved"]
        assert match["confirmed_rate"] == row["alert_quality_confirmed_rate"]
    assert sum(r["cases"] for r in sql["outcome_rows"]) == len(cases)


def test_metric_definitions_document_every_metric():
    names = {m["metric"] for m in metric_definitions()}
    assert {"case_volume", "alert_quality_confirmed_rate",
            "median_hours_to_resolve", "forecast_cases",
            "required_reviewers"} <= names
    assert all(m["definition"] and m["grain"] for m in metric_definitions())


def test_full_report_on_seeded_data():
    report = regulatory_report(generate_cases())
    assert report["cases"] > 1000
    assert {q["queue"] for q in report["queues"]} == {
        "seller_verification", "financial_crimes", "sanctions_screening"}
    assert report["forecast_14d_total_cases"] > 0
    assert set(report["backtest"]["mape_by_queue"]) == {
        "seller_verification", "financial_crimes", "sanctions_screening"}
    assert all(0 <= v < 1 for v in report["backtest"]["mape_by_queue"].values())
