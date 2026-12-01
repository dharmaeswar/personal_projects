"""Tests for the online retail data platform.

All tests run against a fresh seeded warehouse in tmp_path; nothing
touches a cloud service.
"""
import json
import sqlite3
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from retail_platform import api, cost, dag, dataform_runner, generate, ingest
from retail_platform import metadata, transforms, validation

BASE = Path(__file__).resolve().parent.parent


@pytest.fixture()
def warehouse(tmp_path):
    data = tmp_path / "data"
    generate.generate(data)
    db = tmp_path / "warehouse.db"
    conn = ingest.connect(db)
    ingest.load_bronze(conn, data)
    ingest.dedupe_orders(conn)
    ingest.dedupe_clicks(conn)
    ingest.quarantine_orders(conn)
    ingest.quarantine_clicks(conn)
    accepted, late = ingest.stream_clicks(conn)
    transforms.build_silver_orders(conn)
    transforms.build_silver_clicks(conn)
    transforms.build_gold(conn)
    conn.commit()
    yield conn, db, {"accepted": accepted, "late": late}
    conn.close()


def test_generate_counts(tmp_path):
    counts = generate.generate(tmp_path / "data")
    assert counts == {"customers": 400, "products": 150, "orders": 2523,
                      "clicks": 6027, "inventory": 750}


def test_dedupe_removes_duplicate_orders(warehouse):
    conn, _, _ = warehouse
    assert conn.execute("SELECT COUNT(*) FROM bronze_orders").fetchone()[0] == 2523
    assert conn.execute("SELECT COUNT(*) FROM stg_orders_deduped").fetchone()[0] == 2515
    assert conn.execute(
        "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM stg_orders_deduped"
    ).fetchone()[0] == 0


def test_quarantine_catches_planted_defects(warehouse):
    conn, _, _ = warehouse
    reasons = dict(conn.execute(
        "SELECT reason, COUNT(*) FROM quarantine_orders GROUP BY reason").fetchall())
    assert reasons == {"bad_quantity": 5, "unknown_customer": 6,
                       "unknown_product": 4}
    assert conn.execute(
        "SELECT COUNT(*) FROM quarantine_clicks").fetchone()[0] == 5


def test_streaming_watermark_routes_late_events(warehouse):
    _, _, stream = warehouse
    assert stream["late"] == 12
    assert stream["accepted"] == 6005


def test_late_events_retained_not_dropped(warehouse):
    conn, _, stream = warehouse
    late_rows = conn.execute("SELECT event_id FROM late_clicks").fetchall()
    assert len(late_rows) == 12
    late_ids = {r[0] for r in late_rows}
    accepted = conn.execute(
        "SELECT COUNT(*) FROM silver_clicks_stream").fetchone()[0]
    deduped = conn.execute(
        "SELECT COUNT(*) FROM stg_clicks_deduped").fetchone()[0]
    assert accepted + len(late_rows) == deduped == 6017
    in_silver = conn.execute(
        "SELECT COUNT(*) FROM silver_clicks_stream WHERE event_id IN (%s)"
        % ",".join("?" * len(late_ids)), list(late_ids)).fetchone()[0]
    assert in_silver == 0


def test_silver_orders_stitched_and_clean(warehouse):
    conn, _, _ = warehouse
    assert conn.execute("SELECT COUNT(*) FROM silver_orders").fetchone()[0] == 2500
    assert conn.execute(
        "SELECT COUNT(*) FROM silver_orders WHERE order_total <= 0").fetchone()[0] == 0
    assert conn.execute(
        "SELECT COUNT(*) FROM silver_orders WHERE category IS NULL").fetchone()[0] == 0


def test_silver_clicks_exclude_quarantine_and_late(warehouse):
    conn, _, _ = warehouse
    assert conn.execute("SELECT COUNT(*) FROM silver_clicks").fetchone()[0] == 6000


def test_gold_revenue_reconciles_to_silver(warehouse):
    conn, _, _ = warehouse
    gold = conn.execute(
        "SELECT SUM(revenue) FROM agg_daily_revenue").fetchone()[0]
    silver = conn.execute(
        "SELECT SUM(order_total) FROM silver_orders WHERE status='completed'"
    ).fetchone()[0]
    assert abs(gold - silver) < 0.01


def test_validation_all_pass(warehouse):
    conn, _, _ = warehouse
    checks = validation.run_assertions(conn)
    failed = [c for c in checks if c["status"] == "FAIL"]
    assert failed == [], failed
    assert len(checks) == 10


def test_dataform_models_run_and_assert(warehouse):
    conn, _, _ = warehouse
    results = dataform_runner.run_all(conn, BASE / "retail_platform" / "dataform")
    assert {r["table"] for r in results} == {
        "stg_orders", "mart_daily_revenue", "mart_customers"}
    for r in results:
        assert r["rows"] > 0
        assert all(a["status"] == "PASS" for a in r["assertions"]), r


def test_metadata_registry_matches_warehouse(warehouse):
    conn, _, _ = warehouse
    registry = metadata.build_registry(conn)
    assert registry["tables"]["silver_orders"]["rows"] == 2500
    assert set(metadata.lineage_for(registry, "agg_daily_revenue")) == {
        "bronze_customers", "bronze_orders", "bronze_products",
        "fct_orders", "silver_orders"}


def test_cost_model_shows_partitioning_saving(warehouse):
    conn, _, _ = warehouse
    report = cost.analyze(conn)
    assert report["query_model"]["partitioned_saving_pct"] > 90
    assert report["query_model"]["clustered_saving_pct"] > 95
    assert len(report["recommendations"]) == 3


def test_dag_order_and_retry():
    order = dag.topo_order(dag.TASKS)
    assert order.index("ingest_bronze") < order.index("build_gold")
    assert order.index("validate") < order.index("metadata_and_cost")
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 2:
            raise RuntimeError("transient")
        return "ok"

    results = dag.run_dag({"a": {"deps": [], "retries": 2}}, {"a": flaky})
    assert results["a"]["status"] == "success"
    assert results["a"]["attempts"] == 2


def test_api_endpoints(warehouse):
    _, db, _ = warehouse
    server = api.serve(str(db))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/health") as r:
            assert json.load(r)["status"] == "ok"
        with urllib.request.urlopen(base + "/orders?limit=2") as r:
            assert len(json.load(r)) == 2
        with urllib.request.urlopen(base + "/customers/C00001") as r:
            assert json.load(r)["customer_id"] == "C00001"
        with urllib.request.urlopen(base + "/metrics/daily-revenue") as r:
            rows = json.load(r)
            assert rows and all("revenue" in row for row in rows)
        with urllib.request.urlopen(base + "/quality") as r:
            q = json.load(r)
            assert q["quarantine_orders"] == 15
            assert q["late_clicks"] == 12
    finally:
        server.shutdown()
