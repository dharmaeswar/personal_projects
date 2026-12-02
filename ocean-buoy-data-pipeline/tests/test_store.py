"""Tests for the columnar chunk store."""

from datetime import date, datetime

from buoy_pipeline.ingest import Observation
from buoy_pipeline.store import list_chunks, query, read_chunk, write_chunk


def make_obs(station, day, hour, wave=2.0):
    return Observation(
        station_id=station,
        timestamp=datetime(day.year, day.month, day.day, hour),
        wave_height_m=wave, wave_period_s=8.0, wind_speed_ms=6.0,
        wind_dir_deg=270.0, air_temp_c=9.0, sea_temp_c=11.0,
        salinity_psu=33.0, qc_flags=[])


def test_write_and_read_chunk_round_trip(tmp_path):
    day = date(2026, 12, 1)
    rows = [make_obs("46029", day, 0), make_obs("46029", day, 1, wave=2.5)]
    manifest = write_chunk(str(tmp_path), "46029", day, rows)
    assert manifest["rows"] == 2
    assert manifest["flagged_rows"] == 0
    back = read_chunk(str(tmp_path), "46029", day)
    assert len(back) == 2
    assert back[1].wave_height_m == 2.5
    assert back[0].timestamp.hour == 0


def test_write_chunk_filters_other_station_and_day(tmp_path):
    day = date(2026, 12, 1)
    rows = [make_obs("46029", day, 0), make_obs("46050", day, 0),
            make_obs("46029", date(2026, 12, 2), 0)]
    manifest = write_chunk(str(tmp_path), "46029", day, rows)
    assert manifest["rows"] == 1


def test_write_chunk_counts_flagged_rows(tmp_path):
    day = date(2026, 12, 1)
    rows = [make_obs("46029", day, 0)]
    rows[0].qc_flags = ["range:wave_height_m"]
    manifest = write_chunk(str(tmp_path), "46029", day, rows)
    assert manifest["flagged_rows"] == 1
    assert read_chunk(str(tmp_path), "46029", day)[0].qc_flags == ["range:wave_height_m"]


def test_read_missing_chunk_returns_empty(tmp_path):
    assert read_chunk(str(tmp_path), "46029", date(2026, 12, 1)) == []


def test_list_chunks_and_query(tmp_path):
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    write_chunk(str(tmp_path), "46029", d1, [make_obs("46029", d1, 0)])
    write_chunk(str(tmp_path), "46029", d2, [make_obs("46029", d2, 0, wave=3.0)])
    write_chunk(str(tmp_path), "46050", d1, [make_obs("46050", d1, 0)])
    assert list_chunks(str(tmp_path)) == [("46029", d1), ("46029", d2), ("46050", d1)]
    rows = query(str(tmp_path), "46029", d1, d2)
    assert len(rows) == 2
    assert rows[1].wave_height_m == 3.0
    assert query(str(tmp_path), "46029", d2, d2)[0].timestamp.day == 2
