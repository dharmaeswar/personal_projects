"""Tests for the monitoring pass: source-to-target reconciliation
and anomaly detection on daily metric series."""
import pytest

from gtm_analytics.monitoring import (daily_series, detect_anomalies,
                                      reconcile_source_to_target,
                                      run_monitoring)


def test_reconciliation_passes_on_clean_load(conn):
    results = reconcile_source_to_target(conn)
    assert len(results) == 5
    assert all(r["passed"] for r in results)
    by_name = {r["check"]: r for r in results}
    assert by_name["opportunity_rows"]["source_value"] == 8
    assert by_name["opportunity_rows"]["target_value"] == 8
    assert by_name["paid_invoice_amount"]["source_value"] == 127083.33
    assert by_name["usage_event_rows"]["source_value"] == 6
    assert by_name["usage_tokens"]["source_value"] == 6910000


def test_reconciliation_fails_when_target_loses_a_row(conn):
    conn.execute("DELETE FROM fact_pipeline WHERE amount_usd = 240000.0")
    conn.commit()
    results = reconcile_source_to_target(conn)
    failed = [r for r in results if not r["passed"]]
    assert any(r["check"] == "opportunity_amount" for r in failed)
    assert any(r["check"] == "opportunity_rows" for r in failed) is False


def test_detect_anomalies_flags_a_spike():
    series = [("2026-11-01", 100), ("2026-11-02", 102), ("2026-11-03", 98),
              ("2026-11-04", 101), ("2026-11-05", 99), ("2026-11-06", 500)]
    alerts = detect_anomalies(series)
    assert len(alerts) == 1
    assert alerts[0]["label"] == "2026-11-06"
    assert alerts[0]["value"] == 500
    assert alerts[0]["severity"] in ("warning", "critical")


def test_detect_anomalies_quiet_on_flat_series():
    series = [(f"2026-11-0{d}", 100) for d in range(1, 8)]
    assert detect_anomalies(series) == []


def test_detect_anomalies_needs_history():
    # Fewer than MIN_HISTORY points: nothing to compare against.
    assert detect_anomalies([("a", 1), ("b", 1000)]) == []


def test_daily_series_from_loaded_warehouse(conn):
    invoice = daily_series(conn, "invoice")
    assert invoice == [("2026-10-01", 60000.0), ("2026-11-01", 67083.33)]
    usage = daily_series(conn, "usage")
    assert usage == [("2026-11-02", 2060000.0), ("2026-11-03", 4850000.0)]
    with pytest.raises(KeyError):
        daily_series(conn, "nope")


def test_run_monitoring_passes_on_clean_load(conn):
    result = run_monitoring(conn)
    assert result["passed"] is True
    assert result["alert_count"] == 0
    assert result["anomalies"] == []
    assert len(result["reconciliation"]) == 5
