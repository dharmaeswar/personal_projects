"""Tests for production monitoring/alerting and the dimensional mart.

Monitoring tests use small hand-built run-log records so each rule is
exercised directly. Dimensional tests use the real seeded cleansed layer
(222 rows, $23,413.34 revenue) plus small synthetic frames for failure
cases.
"""
import pandas as pd
import pytest

from spark_pipeline.data import generate_raw
from spark_pipeline.dimensional import (
    build_dim_date,
    build_dim_product,
    build_fact_sales,
    validate_star_schema,
)
from spark_pipeline.monitoring import (
    aggregate_run_logs,
    evaluate_alerts,
    render_monitoring_report,
)
from spark_pipeline.transforms import dedupe_latest, filter_valid, join_product_dim, with_derived_columns


def _run_log(**overrides):
    record = {
        "run_id": "r1",
        "stage": "pipeline",
        "status": "SUCCESS",
        "duration_s": 12.5,
        "rows_in": 240,
        "rows_out": 222,
        "rows_quarantined": 14,
        "started_at": "2026-12-02T00:00:00+00:00",
    }
    record.update(overrides)
    return record


def _cleansed():
    raw = generate_raw()
    deduped, _ = dedupe_latest(raw)
    valid, _ = filter_valid(deduped)
    return with_derived_columns(join_product_dim(valid))


# --- monitoring: aggregation ---

def test_aggregate_counts_rows_rates_and_per_stage():
    summary = aggregate_run_logs([_run_log(), _run_log(run_id="r2", stage="lakehouse", rows_in=100, rows_out=98, rows_quarantined=2, duration_s=5.0)])
    assert summary["total_runs"] == 2
    assert summary["failed_runs"] == 0
    assert summary["success_rate"] == 1.0
    assert summary["total_rows_in"] == 340
    assert summary["total_rows_out"] == 320
    assert summary["total_rows_quarantined"] == 16
    assert summary["quarantine_rate"] == pytest.approx(16 / 340, abs=0.0001)
    assert summary["avg_duration_s"] == pytest.approx(8.75)
    assert summary["max_duration_s"] == 12.5
    assert summary["stages"]["pipeline"]["runs"] == 1
    assert summary["stages"]["lakehouse"]["rows_out"] == 98


def test_aggregate_empty_logs_reports_zero_runs():
    summary = aggregate_run_logs([])
    assert summary["total_runs"] == 0
    assert summary["failed_runs"] == 0
    assert summary["success_rate"] == 0.0
    assert summary["quarantine_rate"] == 0.0
    assert summary["stages"] == {}


def test_aggregate_counts_failed_runs():
    summary = aggregate_run_logs([_run_log(), _run_log(run_id="r2", status="FAILED", rows_out=0)])
    assert summary["failed_runs"] == 1
    assert summary["success_rate"] == 0.5


# --- monitoring: alert rules ---

def test_quarantine_rate_above_threshold_warns():
    summary = aggregate_run_logs([_run_log()])  # 14/240 = 5.8% > 5%
    alerts = evaluate_alerts(summary, True)
    assert len(alerts) == 1
    assert alerts[0]["severity"] == "WARN"
    assert alerts[0]["rule"] == "quarantine_rate_high"


def test_clean_run_raises_no_alerts():
    summary = aggregate_run_logs([_run_log(rows_in=200, rows_out=200, rows_quarantined=0)])
    assert evaluate_alerts(summary, True) == []


def test_failed_run_raises_critical_stage_alert():
    summary = aggregate_run_logs([_run_log(status="FAILED", rows_out=0)])
    alerts = evaluate_alerts(summary, True)
    by_rule = {a["rule"]: a for a in alerts}
    assert by_rule["stage_failed"]["severity"] == "CRITICAL"
    assert by_rule["no_rows_loaded"]["severity"] == "CRITICAL"


def test_failed_reconciliation_raises_critical_alert():
    summary = aggregate_run_logs([_run_log()])
    alerts = evaluate_alerts(summary, False)
    assert any(a["rule"] == "reconciliation_failed" and a["severity"] == "CRITICAL" for a in alerts)


def test_duration_over_sla_warns():
    summary = aggregate_run_logs([_run_log(duration_s=900.0, rows_quarantined=0)])
    alerts = evaluate_alerts(summary, True)
    assert any(a["rule"] == "duration_sla_breach" and a["severity"] == "WARN" for a in alerts)


def test_custom_thresholds_change_alerts():
    summary = aggregate_run_logs([_run_log()])  # 5.8% quarantine rate
    alerts = evaluate_alerts(summary, True, {"quarantine_rate_warn": 0.10})
    assert alerts == []


def test_monitoring_report_lists_alerts():
    summary = aggregate_run_logs([_run_log()])
    alerts = evaluate_alerts(summary, True)
    report = render_monitoring_report(summary, alerts)
    assert "quarantine_rate=5.8%" in report
    assert "[WARN] quarantine_rate_high" in report
    assert "alerts=1" in report


# --- dimensional mart ---

def test_dim_product_has_four_rows_with_surrogate_keys():
    dim = build_dim_product()
    assert len(dim) == 4
    assert list(dim["product_key"]) == [1, 2, 3, 4]
    assert dim["product_code"].is_unique
    assert set(dim["product_code"]) == {"P100", "P200", "P300", "P400"}


def test_dim_date_covers_the_allowed_window():
    dim = build_dim_date()
    assert len(dim) == 48  # 2026-10-01 .. 2026-11-17
    assert dim["date_key"].min() == 20261001
    assert dim["date_key"].max() == 20261117
    assert dim["date_key"].is_unique
    assert set(dim.columns) >= {"date_key", "date", "year", "month", "quarter", "is_weekend"}


def test_fact_sales_reconciles_to_cleansed_revenue():
    cleansed = _cleansed()
    fact = build_fact_sales(cleansed)
    assert round(float(fact["total_revenue"].sum()), 2) == pytest.approx(23413.34, abs=0.01)
    assert int(fact["orders"].sum()) == 222
    assert int(fact["total_quantity"].sum()) == int(cleansed["quantity"].sum())


def test_star_schema_validates_all_pass_on_real_data():
    cleansed = _cleansed()
    fact = build_fact_sales(cleansed)
    checks = validate_star_schema(fact, build_dim_product(), build_dim_date(), 23413.34)
    assert len(checks) == 5
    assert all(status == "PASS" for _, status, _ in checks)


def test_star_schema_catches_unknown_product_fk():
    cleansed = _cleansed()
    fact = build_fact_sales(cleansed)
    bad = fact.copy()
    bad.loc[0, "product_code"] = "P999"
    checks = validate_star_schema(bad, build_dim_product(), build_dim_date(), 23413.34)
    by_name = {name: status for name, status, _ in checks}
    assert by_name["fk_product"] == "FAIL"
    assert by_name["revenue_reconciled"] == "PASS"  # revenue unchanged, only the FK is bad


def test_star_schema_catches_duplicate_grain_and_revenue_drift():
    cleansed = _cleansed()
    fact = build_fact_sales(cleansed)
    duped = pd.concat([fact, fact.iloc[[0]]], ignore_index=True)
    checks = validate_star_schema(duped, build_dim_product(), build_dim_date(), 23413.34)
    by_name = {name: status for name, status, _ in checks}
    assert by_name["grain_unique"] == "FAIL"
    assert by_name["revenue_reconciled"] == "FAIL"


def test_full_monitoring_run_end_to_end(tmp_path):
    from run_monitoring import run

    summary, monitor_summary, alerts, fact, dim_product, dim_date, mart_checks = run(tmp_path)
    assert summary["cleansed_rows"] == 222
    assert monitor_summary["total_runs"] == 1
    assert monitor_summary["quarantine_rate"] == pytest.approx(14 / 240, abs=0.0001)
    assert any(a["rule"] == "quarantine_rate_high" for a in alerts)
    assert len(fact) > 0
    assert len(dim_product) == 4
    assert len(dim_date) == 48
    assert all(status == "PASS" for _, status, _ in mart_checks)
    assert (tmp_path / "pipeline_tables" / "cleansed.parquet").exists()
