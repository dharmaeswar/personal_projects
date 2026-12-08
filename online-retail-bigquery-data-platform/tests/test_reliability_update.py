"""Tests for the Dec 8, 2026 reliability update (Home Depot Data
Engineer II, Req200367): SLO evaluation, anomaly detection, triage,
and the latest-run read-back from real pipeline outputs.
"""
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from retail_platform import reliability

BASE = {"run_id": "2026-11-15", "rows_in": 2523, "rows_out": 2500,
        "quarantined": 15, "duration_s": 41.0, "validation_passed": 10,
        "validation_total": 10, "freshness_hours": 6.4, "api_up": True}


def _history(n=3, **overrides):
    prior = [dict(BASE, run_id=f"2026-11-0{i}") for i in range(1, n + 1)]
    latest = dict(BASE, run_id="2026-11-15", **overrides)
    return prior + [latest]


def test_slos_all_pass_on_stable_run():
    results = reliability.evaluate_slos(_history())
    assert all(r["status"] == "PASS" for r in results)
    assert len(results) == 4


def test_slo_freshness_breach():
    results = reliability.evaluate_slos(
        _history(freshness_hours=30.0))
    freshness = next(r for r in results if r["slo"] == "freshness_hours")
    assert freshness["status"] == "BREACH"
    assert freshness["value"] == 30.0


def test_slo_validation_breach():
    results = reliability.evaluate_slos(
        _history(validation_passed=8, validation_total=10))
    rate = next(r for r in results
                if r["slo"] == "validation_pass_rate")
    assert rate["status"] == "BREACH"
    assert rate["value"] == 0.8


def test_slo_quarantine_breach():
    results = reliability.evaluate_slos(_history(quarantined=200))
    q = next(r for r in results if r["slo"] == "quarantine_rate")
    assert q["status"] == "BREACH"


def test_slo_availability_breach_when_api_down():
    results = reliability.evaluate_slos(_history(api_up=False))
    avail = next(r for r in results if r["slo"] == "availability")
    assert avail["status"] == "BREACH"
    assert avail["value"] == 0.0


def test_no_anomalies_on_stable_run():
    assert reliability.detect_anomalies(_history()) == []


def test_volume_drop_flagged():
    findings = reliability.detect_anomalies(_history(rows_in=1500))
    assert [f["kind"] for f in findings] == ["volume_drop"]
    assert findings[0]["ratio"] < 0.8


def test_duration_spike_flagged():
    findings = reliability.detect_anomalies(_history(duration_s=120.0))
    assert [f["kind"] for f in findings] == ["duration_spike"]


def test_quarantine_spike_flagged():
    findings = reliability.detect_anomalies(_history(quarantined=60))
    assert [f["kind"] for f in findings] == ["quarantine_spike"]


def test_triage_volume_drop_is_critical_with_action():
    triage = reliability.triage_anomaly({"kind": "volume_drop"})
    assert triage["severity"] == "CRITICAL"
    assert "on-call" in triage["action"]


def test_report_counts_breaches_and_anomalies():
    report = reliability.reliability_report(
        _history(rows_in=1500, freshness_hours=30.0))
    assert report["slo_breaches"] == 1
    assert len(report["anomalies"]) == 1
    assert report["anomalies"][0]["severity"] == "CRITICAL"
    assert report["runs"] == 4


def test_latest_run_reads_real_pipeline_outputs(tmp_path):
    work = tmp_path / "work"
    (work / "output").mkdir(parents=True)
    checks = [{"name": "a", "status": "PASS"},
              {"name": "b", "status": "FAIL"}]
    (work / "output" / "validation.json").write_text(json.dumps(checks))
    conn = sqlite3.connect(work / "warehouse.db")
    conn.execute("CREATE TABLE bronze_orders (order_id TEXT)")
    conn.execute("CREATE TABLE silver_orders (order_id TEXT)")
    conn.execute("CREATE TABLE quarantine_orders (order_id TEXT)")
    conn.executemany("INSERT INTO bronze_orders VALUES (?)",
                     [("o1",), ("o2",), ("o3",)])
    conn.executemany("INSERT INTO silver_orders VALUES (?)",
                     [("o1",), ("o2",)])
    conn.execute("INSERT INTO quarantine_orders VALUES ('o3')")
    conn.commit()
    conn.close()
    latest = reliability.latest_run_from_work(work)
    assert latest is not None
    assert latest["rows_in"] == 3
    assert latest["rows_out"] == 2
    assert latest["quarantined"] == 1
    assert latest["validation_passed"] == 1
    assert latest["validation_total"] == 2


def test_latest_run_returns_none_without_outputs(tmp_path):
    assert reliability.latest_run_from_work(tmp_path / "missing") is None


def test_run_history_has_seven_days_with_fallback(tmp_path):
    history = reliability.run_history(tmp_path / "missing")
    assert len(history) == 7
    assert history[-1]["rows_in"] == 2523
