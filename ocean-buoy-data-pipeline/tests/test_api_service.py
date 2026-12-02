"""Tests for daily aggregates, the service, and the HTTP API."""

import json
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

import pytest

from buoy_pipeline.analysis import anomaly_summary, daily_summary
from buoy_pipeline.ingest import Observation
from buoy_pipeline.service import process_batch
from buoy_pipeline.api import make_handler
from http.server import ThreadingHTTPServer
import threading


def obs(station, minute, wave=2.0, sea_temp=11.0, flags=None):
    return Observation(
        station_id=station,
        timestamp=datetime(2026, 12, 1) + timedelta(minutes=minute),
        wave_height_m=wave, wave_period_s=8.0, wind_speed_ms=6.0,
        wind_dir_deg=270.0, air_temp_c=9.0, sea_temp_c=sea_temp,
        salinity_psu=33.0, qc_flags=list(flags or []))


def test_daily_summary_uses_good_rows_only():
    rows = [obs("46029", 0, wave=2.0), obs("46029", 10, wave=4.0),
            obs("46029", 20, wave=99.0, flags=["range:wave_height_m"])]
    summary = daily_summary("46029", date(2026, 12, 1), rows)
    assert summary["samples"] == 3
    assert summary["good_samples"] == 2
    assert summary["mean_wave_height_m"] == 3.0
    assert summary["max_wave_height_m"] == 4.0
    assert summary["qc_pass_pct"] == 66.7


def test_daily_summary_empty_day():
    summary = daily_summary("46029", date(2026, 12, 1), [])
    assert summary["samples"] == 0
    assert summary["mean_wave_height_m"] is None
    assert summary["qc_pass_pct"] == 0.0


def test_anomaly_summary_counts_by_kind():
    rows = [obs("46029", 0, flags=["range:wave_height_m"]),
            obs("46029", 10, flags=["spike:sea_temp_c", "range:sea_temp_c"]),
            obs("46029", 20)]
    summary = anomaly_summary(rows)
    assert summary["total"] == 3
    assert summary["flagged"] == 2
    assert summary["by_kind"] == {"range": 2, "spike": 1}


def test_process_batch_end_to_end(tmp_path):
    raw = [
        {"station_id": "46029", "timestamp": "2026-12-01T00:00:00",
         "wave_height_m": 2.0, "sea_temp_c": 11.0},
        {"station_id": "46029", "timestamp": "2026-12-01T00:10:00",
         "wave_height_m": 45.0, "sea_temp_c": 11.0},
        {"station_id": "46029"},  # parse error
    ]
    report = process_batch(raw, str(tmp_path))
    assert report["received"] == 3
    assert report["parsed"] == 2
    assert len(report["parse_errors"]) == 1
    assert report["chunks_written"] == 1
    assert report["qc"]["by_kind"]["range"] == 1
    assert report["daily_summaries"][0]["samples"] == 2


def _start_server(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(str(tmp_path)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _get(base, path):
    with urllib.request.urlopen(base + path) as resp:
        return resp.status, json.loads(resp.read())


def test_api_endpoints(tmp_path):
    raw = [{"station_id": "46029", "timestamp": "2026-12-01T00:00:00",
            "wave_height_m": 2.0, "sea_temp_c": 11.0}]
    process_batch(raw, str(tmp_path))
    server, base = _start_server(tmp_path)
    try:
        status, body = _get(base, "/buoys")
        assert status == 200 and body == {"buoys": ["46029"]}
        status, body = _get(base, "/observations?station=46029&from=2026-12-01&to=2026-12-01")
        assert len(body["observations"]) == 1
        assert body["observations"][0]["wave_height_m"] == 2.0
        status, body = _get(base, "/daily-summary?station=46029&date=2026-12-01")
        assert body["samples"] == 1
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _get(base, "/nope")
        assert excinfo.value.code == 404
    finally:
        server.shutdown()


def test_api_ingest_post(tmp_path):
    server, base = _start_server(tmp_path)
    try:
        payload = json.dumps({"records": [
            {"station_id": "46050", "timestamp": "2026-12-01T00:00:00",
             "wave_height_m": 1.5, "sea_temp_c": 10.5}]}).encode()
        req = urllib.request.Request(base + "/ingest", data=payload,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as resp:
            body = json.loads(resp.read())
        assert resp.status == 200
        assert body["parsed"] == 1
        assert body["chunks_written"] == 1
    finally:
        server.shutdown()
