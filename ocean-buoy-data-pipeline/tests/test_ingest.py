"""Tests for buoy record parsing."""

import pytest

from buoy_pipeline.ingest import IngestError, parse_csv, parse_record, parse_records


def good_record(**overrides):
    record = {
        "station_id": "46029",
        "timestamp": "2026-12-01T00:00:00",
        "wave_height_m": 2.1,
        "wave_period_s": 8.4,
        "wind_speed_ms": 6.2,
        "wind_dir_deg": 270,
        "air_temp_c": 9.5,
        "sea_temp_c": 11.0,
        "salinity_psu": 33.1,
    }
    record.update(overrides)
    return record


def test_parse_record_happy_path():
    obs = parse_record(good_record())
    assert obs.station_id == "46029"
    assert obs.wave_height_m == 2.1
    assert obs.salinity_psu == 33.1
    assert obs.qc_flags == []


def test_parse_record_accepts_space_timestamp():
    obs = parse_record(good_record(timestamp="2026-12-01 00:10:00"))
    assert obs.timestamp.hour == 0 and obs.timestamp.minute == 10


def test_parse_record_missing_station_rejected():
    with pytest.raises(IngestError):
        parse_record(good_record(station_id=""))


def test_parse_record_missing_timestamp_rejected():
    record = good_record()
    del record["timestamp"]
    with pytest.raises(IngestError):
        parse_record(record)


def test_parse_record_bad_timestamp_rejected():
    with pytest.raises(IngestError):
        parse_record(good_record(timestamp="not-a-date"))


def test_parse_record_non_numeric_rejected():
    with pytest.raises(IngestError):
        parse_record(good_record(wave_height_m="tall"))


def test_parse_record_mm_becomes_none():
    obs = parse_record(good_record(salinity_psu="MM", sea_temp_c=""))
    assert obs.salinity_psu is None
    assert obs.sea_temp_c is None


def test_parse_records_collects_errors_without_aborting():
    observations, errors = parse_records(
        [good_record(), {"station_id": "46029"}, good_record(wave_height_m=3.0)])
    assert len(observations) == 2
    assert len(errors) == 1
    assert "timestamp" in errors[0]["error"]


def test_parse_csv_round_trip_and_error_line():
    text = ("station_id,timestamp,wave_height_m,sea_temp_c\n"
            "46029,2026-12-01T00:00:00,2.1,11.0\n"
            "46029,2026-12-01T00:10:00,bad,11.0\n"
            "46050,2026-12-01T00:00:00,1.8,10.5\n")
    observations, errors = parse_csv(text)
    assert len(observations) == 2
    assert len(errors) == 1
    assert errors[0]["line"] == 3
    assert observations[1].station_id == "46050"
