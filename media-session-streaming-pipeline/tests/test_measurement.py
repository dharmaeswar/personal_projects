"""Tests for session_stream.measurement (daily measurement + BigQuery DDL)."""
import pandas as pd
import pytest

from session_stream import measurement as m


def _sessions():
    return pd.DataFrame([
        {"session_id": "s1", "user_id": "u1", "title_id": "title-001",
         "device": "tv", "region": "us-east", "app": "video",
         "session_start": pd.Timestamp("2026-12-01 10:00", tz="UTC"),
         "session_end": pd.Timestamp("2026-12-01 10:30", tz="UTC"),
         "duration_seconds": 1800.0, "event_count": 12,
         "max_playhead_seconds": 1800.0, "error_count": 0},
        {"session_id": "s2", "user_id": "u1", "title_id": "title-002",
         "device": "mobile", "region": "us-east", "app": "video",
         "session_start": pd.Timestamp("2026-12-01 11:00", tz="UTC"),
         "session_end": pd.Timestamp("2026-12-01 11:10", tz="UTC"),
         "duration_seconds": 600.0, "event_count": 6,
         "max_playhead_seconds": 600.0, "error_count": 2},
        {"session_id": "s3", "user_id": "u2", "title_id": "title-001",
         "device": "web", "region": "us-west", "app": "sports",
         "session_start": pd.Timestamp("2026-12-02 09:00", tz="UTC"),
         "session_end": pd.Timestamp("2026-12-02 09:20", tz="UTC"),
         "duration_seconds": 1200.0, "event_count": 8,
         "max_playhead_seconds": 1200.0, "error_count": 0},
    ])


def _events():
    rows = []
    for i, etype in enumerate(["session_start", "ad_start", "ad_end",
                               "heartbeat", "error", "session_end"]):
        rows.append({"event_id": f"e{i}", "session_id": "s1", "user_id": "u1",
                     "title_id": "title-001", "event_type": etype,
                     "event_ts": pd.Timestamp("2026-12-01 10:00", tz="UTC"),
                     "playhead_seconds": 10.0, "bitrate_kbps": 2500.0})
    rows.append({"event_id": "e9", "session_id": "s3", "user_id": "u2",
                 "title_id": "title-001", "event_type": "session_start",
                 "event_ts": pd.Timestamp("2026-12-02 09:00", tz="UTC"),
                 "playhead_seconds": 0.0, "bitrate_kbps": 2500.0})
    return pd.DataFrame(rows)


def test_daily_measurement_counts_sessions_and_viewers():
    out = m.daily_measurement(_sessions(), _events())
    assert out["2026-12-01"]["sessions"] == 2
    assert out["2026-12-01"]["unique_viewers"] == 1
    assert out["2026-12-02"]["sessions"] == 1
    assert out["2026-12-02"]["unique_viewers"] == 1


def test_daily_measurement_watch_minutes_and_avg():
    out = m.daily_measurement(_sessions(), _events())
    assert out["2026-12-01"]["total_watch_minutes"] == 40.0
    assert out["2026-12-01"]["avg_session_seconds"] == 1200.0


def test_daily_measurement_error_rate_and_sessions_with_errors():
    out = m.daily_measurement(_sessions(), _events())
    assert out["2026-12-01"]["error_rate"] == pytest.approx(2 / 18, abs=1e-4)
    assert out["2026-12-01"]["sessions_with_errors"] == 1
    assert out["2026-12-02"]["error_rate"] == 0.0


def test_daily_measurement_ad_completion():
    out = m.daily_measurement(_sessions(), _events())
    assert out["2026-12-01"]["ad_starts"] == 1
    assert out["2026-12-01"]["ad_ends"] == 1
    assert out["2026-12-01"]["ad_completion_rate"] == 1.0
    assert out["2026-12-02"]["ad_completion_rate"] is None


def test_daily_measurement_empty_inputs():
    empty = pd.DataFrame()
    assert m.daily_measurement(empty, _events()) == {}
    assert m.daily_measurement(_sessions(), empty) == {}


def test_daily_measurement_carries_cdn_report():
    report = {"cache_hit_ratio": 0.87, "total_rebuffer_seconds": 42.5,
              "worst_pop": "pop-eu"}
    out = m.daily_measurement(_sessions(), _events(), cdn_report=report)
    assert out["2026-12-01"]["cache_hit_ratio"] == 0.87
    assert out["2026-12-01"]["total_rebuffer_seconds"] == 42.5
    assert out["2026-12-01"]["worst_pop"] == "pop-eu"


def test_measurement_rows_flatten_sorted():
    summary = m.daily_measurement(_sessions(), _events())
    rows = m.measurement_rows(summary)
    assert list(rows.columns) == ["event_date", "metric", "value"]
    assert rows["event_date"].tolist() == sorted(rows["event_date"].tolist())
    assert len(rows) == sum(len(v) for v in summary.values())


def test_bigquery_ddl_fact_table():
    ddl = m.bigquery_ddl("media_gold", "fact_session",
                         m.GOLD_FACT_COLUMNS, partition_column="session_start")
    assert "CREATE TABLE IF NOT EXISTS `media_gold.fact_session`" in ddl
    assert "session_id STRING" in ddl
    assert "duration_seconds FLOAT64" in ddl
    assert "PARTITION BY DATE(session_start)" in ddl


def test_bigquery_ddl_rejects_bad_identifiers_and_types():
    with pytest.raises(ValueError):
        m.bigquery_ddl("bad-name", "fact_session", m.GOLD_FACT_COLUMNS)
    with pytest.raises(ValueError):
        m.bigquery_ddl("media_gold", "fact_session", [])
    with pytest.raises(ValueError):
        m.bigquery_ddl("media_gold", "fact_session",
                       [("session_id", "VARCHAR")])
    with pytest.raises(ValueError):
        m.bigquery_ddl("media_gold", "fact_session",
                       m.GOLD_FACT_COLUMNS, partition_column="nope")


def test_write_measurement_round_trips(tmp_path):
    summary = m.daily_measurement(_sessions(), _events())
    result = m.write_measurement(summary, tmp_path)
    assert result["dates"] == 2
    assert result["metrics"] > 0
    assert (tmp_path / "measurement_summary.json").exists()
    assert (tmp_path / "measurement_dashboard.csv").exists()
    rows = pd.read_csv(tmp_path / "measurement_dashboard.csv")
    assert set(rows["metric"]) >= {"sessions", "unique_viewers",
                                   "total_watch_minutes"}
