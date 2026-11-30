"""Tests for telemetry ingestion and validation."""

from bas_controller.telemetry import Reading, TelemetryStore


def _reading(**overrides):
    base = {"zone_id": "Z-1", "ts": "2026-11-30T08:00:00", "temp_c": 22.0,
            "humidity_pct": 45.0, "co2_ppm": 800, "damper_pct": 10.0}
    base.update(overrides)
    return Reading(**base)


def test_valid_reading_stored_and_latest_tracked():
    store = TelemetryStore()
    ok, problems = store.ingest(_reading())
    assert ok is True and problems == []
    assert store.count() == 1
    assert store.latest["Z-1"].temp_c == 22.0
    store.close()


def test_out_of_range_temperature_rejected():
    store = TelemetryStore()
    ok, problems = store.ingest(_reading(temp_c=75.0))
    assert ok is False
    assert any("temp_c" in p for p in problems)
    assert store.count() == 0
    store.close()


def test_bad_humidity_and_co2_rejected():
    store = TelemetryStore()
    ok, problems = store.ingest(_reading(humidity_pct=140.0, co2_ppm=9000))
    assert ok is False
    assert len(problems) == 2
    store.close()


def test_batch_ingest_counts_stored_and_rejected():
    store = TelemetryStore()
    result = store.ingest_batch([_reading(), _reading(temp_c=-30.0),
                                 _reading(zone_id="Z-2")])
    assert result["stored"] == 2
    assert result["rejected"] == 1
    assert result["reasons"]
    store.close()


def test_readings_for_zone_newest_first():
    store = TelemetryStore()
    store.ingest(_reading(ts="2026-11-30T08:00:00"))
    store.ingest(_reading(ts="2026-11-30T08:05:00", temp_c=22.5))
    rows = store.readings_for_zone("Z-1")
    assert rows[0]["ts"] == "2026-11-30T08:05:00"
    assert rows[1]["temp_c"] == 22.0
    store.close()
