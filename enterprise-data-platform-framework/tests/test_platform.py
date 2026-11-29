"""Tests for the Enterprise Data Platform Framework (stdlib + pytest)."""
from __future__ import annotations

import json
import os
import threading
import urllib.request

import pytest

from data_platform import DataPlatform
from data_platform.connectors import ApiConnector, ConnectorError, ConnectorRegistry, FileConnector
from data_platform.events import EventBus
from data_platform.lake import DataLake, LakeError
from data_platform.pipeline import PipelineError, load_pipeline
from data_platform.quality import run_checks
from data_platform.service import serve
from data_platform.transforms import apply_transforms


# ---------------------------------------------------------------- connectors
def test_file_connector_csv(tmp_path):
    path = tmp_path / "in.csv"
    path.write_text("a,b\n1,x\n2,y\n", encoding="utf-8")
    conn = FileConnector(str(path))
    rows = list(conn.read())
    assert rows == [{"a": "1", "b": "x"}, {"a": "2", "b": "y"}]
    assert conn.rows_read == 2 and conn.rows_failed == 0


def test_file_connector_jsonl_skips_bad_lines(tmp_path):
    path = tmp_path / "in.jsonl"
    path.write_text('{"a": 1}\nnot json\n{"a": 2}\n', encoding="utf-8")
    conn = FileConnector(str(path))
    rows = list(conn.read())
    assert rows == [{"a": 1}, {"a": 2}]
    assert conn.rows_failed == 1 and len(conn.errors) == 1


def test_file_connector_missing_file_raises():
    with pytest.raises(ConnectorError):
        list(FileConnector("/no/such/file.csv").read())


def test_api_connector_paginates():
    data = [{"i": i} for i in range(250)]
    conn = ApiConnector(lambda page, size: data[page * size:(page + 1) * size], page_size=100)
    rows = list(conn.read())
    assert len(rows) == 250 and conn.pages_read == 4  # 3 data pages + empty terminator


def test_registry_unknown_connector():
    with pytest.raises(ConnectorError):
        ConnectorRegistry().get("nope")


# ---------------------------------------------------------------- transforms
def test_cast_types_and_add_column():
    rows = [{"qty": "3", "price": "10.5"}]
    out = apply_transforms(rows, [
        {"name": "cast_types", "params": {"casts": {"qty": "int", "price": "float"}}},
        {"name": "add_column", "params": {"field": "total", "expression": "qty * price"}},
    ])
    assert out == [{"qty": 3, "price": 10.5, "total": 31.5}]


def test_cast_failure_raises():
    with pytest.raises(ValueError):
        apply_transforms([{"qty": "abc"}], [
            {"name": "cast_types", "params": {"casts": {"qty": "int"}}}])


def test_filter_and_dedupe_and_rename():
    rows = [{"id": 1, "v": 5}, {"id": 1, "v": 5}, {"id": 2, "v": -1}]
    out = apply_transforms(rows, [
        {"name": "dedupe", "params": {"keys": ["id"]}},
        {"name": "filter_rows", "params": {"expression": "v > 0"}},
        {"name": "rename_columns", "params": {"mapping": {"v": "value"}}},
    ])
    assert out == [{"id": 1, "value": 5}]


def test_drop_nulls():
    rows = [{"a": 1, "b": ""}, {"a": 2, "b": "x"}]
    assert apply_transforms(rows, [{"name": "drop_nulls", "params": {"fields": ["b"]}}]) == [{"a": 2, "b": "x"}]


def test_unknown_transform_raises():
    with pytest.raises(ValueError):
        apply_transforms([{"a": 1}], [{"name": "nope", "params": {}}])


# ------------------------------------------------------------------- lake
def test_lake_write_read_roundtrip(tmp_path):
    lake = DataLake(str(tmp_path / "lake"))
    entry = lake.write("silver", "holdings", [{"a": 1}, {"a": 2}], partition="d=2026-11-27")
    assert entry["version"] == 1 and entry["rows"] == 2
    assert lake.read("silver", "holdings") == [{"a": 1}, {"a": 2}]
    assert lake.read("silver", "holdings", partition="d=2026-11-27") == [{"a": 1}, {"a": 2}]
    assert lake.read("silver", "missing") == []


def test_lake_versions_increment(tmp_path):
    lake = DataLake(str(tmp_path / "lake"))
    lake.write("bronze", "ds", [{"a": 1}])
    entry = lake.write("bronze", "ds", [{"a": 2}])
    assert entry["version"] == 2
    assert len(lake.read("bronze", "ds")) == 2


def test_lake_bad_zone_and_dataset(tmp_path):
    lake = DataLake(str(tmp_path / "lake"))
    with pytest.raises(LakeError):
        lake.write("platinum", "ds", [])
    with pytest.raises(LakeError):
        lake.write("silver", "../escape", [])


def test_lake_lineage(tmp_path):
    lake = DataLake(str(tmp_path / "lake"))
    lake.write("silver", "ds", [{"a": 1}], run_id="run-1")
    entries = lake.lineage("ds")
    assert len(entries) == 1 and entries[0]["run_id"] == "run-1"


# ---------------------------------------------------------------- quality
def test_quality_quarantine():
    rows = [{"id": 1, "qty": 5}, {"id": 2, "qty": -3}, {"id": 1, "qty": 7}, {"id": 3, "qty": None}]
    good, bad, report = run_checks(rows, [
        {"name": "range", "field": "qty", "minimum": 0, "maximum": None},
        {"name": "uniqueness", "field": "id"},
    ])
    assert len(good) == 1 and good[0]["id"] == 1 and good[0]["qty"] == 5
    assert len(bad) == 3
    assert all("_dq_failures" in r for r in bad)
    assert report["total"] == 4 and report["quarantined"] == 3


def test_quality_unknown_check_raises():
    with pytest.raises(ValueError):
        run_checks([{"a": 1}], [{"name": "nope", "field": "a"}])


# ------------------------------------------------------------------- events
def test_event_bus_publish_subscribe_replay(tmp_path):
    bus = EventBus(log_path=str(tmp_path / "events.jsonl"))
    seen = []
    bus.subscribe("orders", seen.append)
    bus.publish("orders", {"id": 1})
    bus.publish("other", {"id": 2})
    assert len(seen) == 1 and seen[0]["payload"] == {"id": 1}
    assert len(bus.replay("orders")) == 1
    assert len(bus.replay()) == 2
    assert len(bus.load_log()) == 2


def test_event_bus_bad_subscriber_does_not_break_publish():
    bus = EventBus()
    bus.subscribe("t", lambda e: 1 / 0)
    event = bus.publish("t", {"x": 1})
    assert event["topic"] == "t" and bus.replay("t")


# ---------------------------------------------------------------- pipeline
def _platform(tmp_path, rows):
    src = tmp_path / "in.csv"
    src.write_text("fund,sec,qty,price\nF1,A,10,2.5\nF1,B,-4,1.0\nF2,A,5,3.0\n", encoding="utf-8")
    platform = DataPlatform(str(tmp_path / "lake"))
    platform.register_file_source("src", str(src), fmt="csv")
    config = {
        "name": "holdings",
        "source": "src",
        "transforms": [
            {"name": "cast_types", "params": {"casts": {"qty": "int", "price": "float"}}},
            {"name": "add_column", "params": {"field": "mv", "expression": "qty * price"}},
        ],
        "quality": [{"name": "range", "field": "qty", "minimum": 1, "maximum": None}],
        "sink": {"zone": "silver", "dataset": "holdings"},
    }
    platform.define_pipeline(config)
    return platform


def test_pipeline_end_to_end(tmp_path):
    platform = _platform(tmp_path, None)
    result = platform.run_pipeline("holdings", partition="d=2026-11-27")
    assert result["status"] == "succeeded"
    assert result["rows_ingested"] == 3
    assert result["rows_written"] == 2
    assert result["rows_quarantined"] == 1
    silver = platform.query("holdings")
    assert len(silver) == 2
    assert silver[0]["mv"] == 25.0
    assert len(platform.query("holdings_quarantine", zone="bronze")) == 1
    assert len(platform.lake.read("bronze", "holdings")) == 3
    assert len(platform.events("pipeline.run.completed")) == 1


def test_pipeline_missing_config_key(tmp_path):
    platform = DataPlatform(str(tmp_path / "lake"))
    with pytest.raises(PipelineError):
        load_pipeline({"name": "x"}, platform.lake, platform.connectors)


def test_pipeline_retries_then_fails(tmp_path):
    calls = {"n": 0}

    def flaky(page, size):
        calls["n"] += 1
        raise RuntimeError("boom")

    platform = DataPlatform(str(tmp_path / "lake"))
    platform.register_api_source("flaky", flaky)
    platform.define_pipeline({"name": "bad", "source": "flaky", "max_retries": 1,
                              "sink": {"zone": "silver", "dataset": "x"}})
    with pytest.raises(Exception):
        platform.run_pipeline("bad")
    assert calls["n"] == 2  # initial attempt + 1 retry
    assert len(platform.events("pipeline.run.failed")) == 1


# ---------------------------------------------------------------------- sdk
def test_sdk_ingest_query_limit(tmp_path):
    platform = DataPlatform(str(tmp_path / "lake"))
    platform.ingest("ds", [{"k": "a", "v": 1}, {"k": "b", "v": 2}], zone="silver")
    assert len(platform.query("ds", where={"k": "a"})) == 1
    assert len(platform.query("ds", limit=1)) == 1
    assert [d["dataset"] for d in platform.list_datasets("silver")] == ["ds"]


def test_sdk_unknown_pipeline(tmp_path):
    platform = DataPlatform(str(tmp_path / "lake"))
    with pytest.raises(KeyError):
        platform.run_pipeline("nope")


# ------------------------------------------------------------------ service
def _serve(platform):
    server = serve(platform, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _get(base, path):
    with urllib.request.urlopen(base + path, timeout=5) as resp:
        return resp.status, json.loads(resp.read())


def test_service_health_datasets_events(tmp_path):
    platform = _platform(tmp_path, None)
    platform.run_pipeline("holdings")
    server, base = _serve(platform)
    try:
        status, body = _get(base, "/health")
        assert status == 200 and body["status"] == "ok"
        status, body = _get(base, "/datasets?zone=silver")
        assert status == 200 and any(d["dataset"] == "holdings" for d in body["datasets"])
        status, body = _get(base, "/datasets/holdings?limit=1")
        assert status == 200 and body["rows"] == 1 and len(body["records"]) == 1
        status, body = _get(base, "/events?topic=pipeline.run.completed")
        assert status == 200 and len(body["events"]) == 1
        with pytest.raises(urllib.error.HTTPError) as excinfo:
            _get(base, "/nope")
        assert excinfo.value.code == 404
    finally:
        server.shutdown()


def test_service_run_pipeline_post(tmp_path):
    platform = _platform(tmp_path, None)
    server, base = _serve(platform)
    try:
        req = urllib.request.Request(
            base + "/pipelines/run",
            data=json.dumps({"pipeline": "holdings"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = json.loads(resp.read())
        assert resp.status == 200 and body["status"] == "succeeded"
        assert body["rows_written"] == 2
    finally:
        server.shutdown()
