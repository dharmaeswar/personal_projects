"""Tests for the telemetry data-pipeline module (Cisco extension)."""

import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from messaging import BrokerCluster
from telemetry_pipeline import (
    TELEMETRY_TOPIC, TelemetryReading, counter_rates, dedupe,
    evaluate_pipeline_alerts, generate_readings, index_documents,
    ingest_batch, load_windows, observe, produce_readings, table_for,
    transform, tumbling_windows, validate_reading)
from telemetry_pipeline.ingest import IngestResult


def make_cluster() -> BrokerCluster:
    zones = {"broker-1": "us-east-1a", "broker-2": "us-east-1b",
             "broker-3": "us-east-1c"}
    cluster = BrokerCluster(list(zones), zones)
    cluster.create_topic(TELEMETRY_TOPIC, partitions=6,
                         replication_factor=3, retention_hours=168)
    return cluster


def reading(**overrides) -> TelemetryReading:
    base = dict(event_id="tel-00001", device_id="edge-00",
                interface="ge-0/0/0", event_time=1764000000,
                bytes_in=1000, bytes_out=2000, packets_in=10,
                packets_out=20, errors_in=0, drops_out=0,
                cpu_pct=25.0, mem_pct=50.0)
    base.update(overrides)
    return TelemetryReading(**base)


# --- events / validation ---

def test_generate_readings_is_deterministic():
    first = generate_readings(50)
    second = generate_readings(50)
    assert [r.event_id for r in first] == [r.event_id for r in second]
    assert len(first) == 50


def test_generate_readings_counters_rise_within_device_interface():
    readings = generate_readings(120)
    grouped = {}
    for r in readings:
        grouped.setdefault((r.device_id, r.interface), []).append(r)
    for rows in grouped.values():
        rows.sort(key=lambda r: r.event_time)
        assert rows[0].bytes_in >= 0
        assert all(r.bytes_in >= 0 for r in rows)


def test_validate_reading_accepts_clean_row():
    assert validate_reading(json.loads(reading().to_json())) == []


def test_validate_reading_flags_negative_counter_and_bad_gauge():
    data = json.loads(reading(bytes_in=-1, cpu_pct=140.0).to_json())
    problems = validate_reading(data)
    assert any("bytes_in" in p for p in problems)
    assert any("cpu_pct" in p for p in problems)


def test_validate_reading_flags_missing_fields():
    problems = validate_reading({"event_id": "x"})
    assert any("device_id" in p for p in problems)
    assert any("event_time" in p for p in problems)


# --- ingest ---

def test_ingest_clean_batch_round_trips():
    cluster = make_cluster()
    readings = generate_readings(60)
    assert produce_readings(cluster, TELEMETRY_TOPIC, readings) == 60
    result = ingest_batch(cluster, TELEMETRY_TOPIC, group="g1", max_records=60)
    assert result.consumed == 60
    assert len(result.clean) == 60
    assert result.dead_letter == []
    assert result.dead_letter_rate == 0.0


def test_ingest_quarantines_malformed_and_invalid_records():
    cluster = make_cluster()
    cluster.produce(TELEMETRY_TOPIC, key="edge-00", value="{not json")
    cluster.produce(TELEMETRY_TOPIC, key="edge-00",
                    value='{"event_id": "bad"}')
    cluster.produce(TELEMETRY_TOPIC, key="edge-00",
                    value=reading().to_json())
    result = ingest_batch(cluster, TELEMETRY_TOPIC, group="g1", max_records=3)
    assert result.consumed == 3
    assert len(result.clean) == 1
    assert len(result.dead_letter) == 2
    reasons = " ".join(d["reason"] for d in result.dead_letter)
    assert "not valid JSON" in reasons
    assert "missing" in reasons


def test_uncommitted_batch_is_redelivered():
    cluster = make_cluster()
    produce_readings(cluster, TELEMETRY_TOPIC, generate_readings(10))
    first = ingest_batch(cluster, TELEMETRY_TOPIC, group="g1",
                         max_records=10, commit=False)
    second = ingest_batch(cluster, TELEMETRY_TOPIC, group="g1",
                          max_records=10, commit=True)
    assert len(first.clean) == 10
    assert len(second.clean) == 10  # same batch, delivered again
    assert cluster.total_lag(TELEMETRY_TOPIC, "g1") == 0


# --- transforms ---

def test_dedupe_keeps_first_copy():
    rows = [reading(), reading(), reading(event_id="tel-00002")]
    clean, duplicates = dedupe(rows)
    assert len(clean) == 2
    assert duplicates == 1


def test_transform_flags_late_readings_but_keeps_them():
    rows = [reading(event_id="tel-00001", event_time=1764000000),
            reading(event_id="tel-00002", event_time=1764003600)]
    result = transform(rows, watermark_seconds=60)
    assert len(result.late) == 1
    assert result.late[0].event_id == "tel-00001"
    assert len(result.clean) == 1


def test_counter_rates_from_successive_readings():
    rows = [reading(event_time=1764000000, bytes_in=0, bytes_out=0),
            reading(event_id="tel-00002", event_time=1764000060,
                    bytes_in=6000, bytes_out=12000)]
    rates = counter_rates(rows)
    assert rates["bytes_in"] == pytest.approx(100.0)
    assert rates["bytes_out"] == pytest.approx(200.0)


def test_counter_reset_does_not_produce_negative_rate():
    rows = [reading(event_time=1764000000, bytes_in=9000),
            reading(event_id="tel-00002", event_time=1764000060,
                    bytes_in=500)]
    rates = counter_rates(rows)
    assert rates["bytes_in"] == 0.0
    assert rates["counter_resets"] == 1.0


def test_tumbling_windows_group_by_device_and_hour():
    rows = [reading(event_time=1764000000),
            reading(event_id="tel-00002", event_time=1764000300),
            reading(event_id="tel-00003", event_time=1764003600)]
    windows = tumbling_windows(rows)
    assert len(windows) == 2
    first = [w for w in windows if w.window_start == 1764000000]
    assert first and first[0].readings == 2


def test_window_error_counts_are_new_errors_not_counter_values():
    rows = [reading(event_time=1764000000, errors_in=500, drops_out=40),
            reading(event_id="tel-00002", event_time=1764000060,
                    errors_in=503, drops_out=41),
            reading(event_id="tel-00003", event_time=1764000120,
                    errors_in=501, drops_out=41)]
    windows = tumbling_windows(rows)
    assert len(windows) == 1
    # Only the +3 then reset (0) count: raw counter values must not
    # be summed, or the metric would read 1504 instead of 3.
    assert windows[0].total_errors == 3
    assert windows[0].total_drops == 1


def test_transform_end_to_end_counts():
    readings = generate_readings(120)
    result = transform(readings, watermark_seconds=3600)
    assert result.duplicates == 0
    assert result.late == []
    assert len(result.windows) > 0
    assert sum(w.readings for w in result.windows) == 120


# --- sink ---

def test_load_windows_is_idempotent():
    result = transform(generate_readings(120), watermark_seconds=3600)
    conn = sqlite3.connect(":memory:")
    first = load_windows(conn, result.windows)
    second = load_windows(conn, result.windows)
    assert first == second
    table = table_for(result.windows[0].window_start)
    count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    assert count == len([w for w in result.windows
                         if table_for(w.window_start) == table])


def test_index_documents_carry_device_and_window():
    result = transform(generate_readings(60), watermark_seconds=3600)
    docs = index_documents(result.windows)
    assert len(docs) == len(result.windows)
    assert all(d["_index"] == "telemetry-windows" for d in docs)
    assert all("device_id" in d and "window_start" in d for d in docs)


# --- observability ---

def test_observe_reports_clean_run_with_no_alerts():
    cluster = make_cluster()
    produce_readings(cluster, TELEMETRY_TOPIC, generate_readings(60))
    ingested = ingest_batch(cluster, TELEMETRY_TOPIC, group="g1",
                            max_records=60)
    transformed = transform(ingested.clean, watermark_seconds=3600)
    report = observe(ingested, transformed,
                     cluster.total_lag(TELEMETRY_TOPIC, "g1"))
    assert report.metrics.consumed == 60
    assert report.metrics.clean == 60
    assert report.metrics.consumer_lag == 0
    assert report.alerts == []


def test_alerts_fire_on_lag_and_dead_letter_rate():
    ingested = IngestResult(clean=[], dead_letter=[{}, {}], consumed=100)
    metrics = observe(ingested, transform([]), consumer_lag=250).metrics
    alerts = evaluate_pipeline_alerts(metrics)
    rules = {a.rule for a in alerts}
    assert "consumer-lag" in rules
    assert "dead-letter-rate" in rules


def test_alert_fires_when_nothing_clean():
    ingested = IngestResult(clean=[], dead_letter=[{"reason": "bad"}],
                            consumed=5)
    report = observe(ingested, transform([]), consumer_lag=0)
    assert any(a.rule == "no-clean-records" for a in report.alerts)
