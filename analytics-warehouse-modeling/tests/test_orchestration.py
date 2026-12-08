"""Tests for the Airflow-style DAG orchestration (src/orchestration.py)."""
import pytest

from src.loader import load_reference_data
from src.model import init_warehouse
from src.orchestration import (
    Task,
    build_warehouse_dag,
    run_dag,
    run_warehouse_dag,
    topological_order,
    warehouse_context,
)

ACCOUNTS = [{"account_id": "ACCT-1", "account_name": "A", "account_type": "production",
             "owner_team": "t1", "created_date": "2024-01-01"}]
REGIONS = [{"region_code": "us-east-1", "region_name": "US East", "country": "United States"}]


def _event(eid, date="2026-11-12", cost=4.2, qty=10.0):
    return {"event_id": eid, "account_id": "ACCT-1", "service_code": "COMPUTE",
            "service_name": "Compute Service", "tier": "standard",
            "pricing_model": "on-demand", "region_code": "us-east-1",
            "usage_date": date, "usage_qty": qty, "cost_usd": cost,
            "unit": "vCPU-hours"}


@pytest.fixture
def conn(tmp_path):
    c = init_warehouse(str(tmp_path / "test.db"))
    load_reference_data(c, ACCOUNTS, REGIONS)
    yield c
    c.close()


def test_topological_order_respects_dependencies():
    tasks = [Task("c", lambda ctx: {}, depends_on=["b"]),
             Task("a", lambda ctx: {}),
             Task("b", lambda ctx: {}, depends_on=["a"])]
    assert [t.name for t in topological_order(tasks)] == ["a", "b", "c"]


def test_topological_order_rejects_cycle_and_unknown_dep():
    with pytest.raises(ValueError, match="cycle"):
        topological_order([Task("a", lambda ctx: {}, depends_on=["b"]),
                           Task("b", lambda ctx: {}, depends_on=["a"])])
    with pytest.raises(ValueError, match="unknown task"):
        topological_order([Task("a", lambda ctx: {}, depends_on=["nope"])])


def test_retry_succeeds_after_transient_failure():
    calls = {"n": 0}

    def flaky(ctx):
        calls["n"] += 1
        if calls["n"] < 2:
            raise RuntimeError("transient failure")
        return {"ok": True}

    report = run_dag([Task("flaky", flaky, retries=1)], {})
    assert report["success"] is True
    assert report["tasks"]["flaky"]["status"] == "SUCCESS"
    assert report["tasks"]["flaky"]["attempts"] == 2


def test_failure_skips_downstream_and_marks_run_failed():
    order = []

    def boom(ctx):
        raise RuntimeError("upstream broke")

    def downstream(ctx):
        order.append("ran")
        return {}

    report = run_dag([Task("boom", boom, retries=0),
                      Task("down", downstream, depends_on=["boom"])], {})
    assert report["success"] is False
    assert report["tasks"]["boom"]["status"] == "FAILED"
    assert report["tasks"]["down"]["status"] == "SKIPPED"
    assert order == []


def test_full_warehouse_dag_end_to_end(conn):
    events = [_event("E1"), _event("E2", date="2026-11-11")]
    report = run_warehouse_dag(conn, ACCOUNTS, REGIONS, events,
                               "batch-2026-11-13", "2026-11-13")
    assert report["success"] is True
    assert [t for t in report["tasks"]] == [
        "load_reference_data", "load_usage_events", "quality_checks",
        "build_marts", "reconcile", "publish_bi_datasets"]
    assert all(v["status"] == "SUCCESS" for v in report["tasks"].values())
    assert conn.execute(
        "SELECT COUNT(*) n FROM fact_service_usage").fetchone()["n"] == 2
    assert conn.execute(
        "SELECT COUNT(*) n FROM mart_service_adoption").fetchone()["n"] == 1
    datasets = report["tasks"]["publish_bi_datasets"]["result"]["datasets"]
    assert [d["name"] for d in datasets] == [
        "service_adoption_monthly", "cost_by_tier", "data_quality_by_run"]
    assert all(d["fresh"] for d in datasets)
    logged = conn.execute(
        "SELECT COUNT(*) n FROM dag_run_log").fetchone()["n"]
    assert logged == 6
    audits = conn.execute(
        "SELECT COUNT(*) n FROM audit_log").fetchone()["n"]
    assert audits == 6


def test_warehouse_dag_gate_blocks_marts_on_failed_quality_check(conn):
    # The loader's contracts quarantine bad rows, the fact table has
    # CHECK constraints, and foreign keys are enforced, so force a
    # failure the honest way: run the DAG with a run date 8 days past
    # the newest usage date, so the freshness SLA check fails. The
    # quality gate must then fail and the marts must never be built.
    events = [_event("E1")]
    report = run_warehouse_dag(conn, ACCOUNTS, REGIONS, events,
                               "batch-stale", "2026-11-20")
    assert report["success"] is False
    assert report["tasks"]["quality_checks"]["status"] == "FAILED"
    assert "freshness_sla" in (
        report["tasks"]["quality_checks"]["error"])
    assert report["tasks"]["build_marts"]["status"] == "SKIPPED"
    assert report["tasks"]["publish_bi_datasets"]["status"] == "SKIPPED"


def test_build_warehouse_dag_returns_tasks_and_context():
    tasks = build_warehouse_dag(None, ACCOUNTS, REGIONS, [], "b", "2026-11-13")
    assert [t.name for t in tasks] == [
        "load_reference_data", "load_usage_events", "quality_checks",
        "build_marts", "reconcile", "publish_bi_datasets"]
    ctx = warehouse_context(None, ACCOUNTS, REGIONS, [], "b", "2026-11-13")
    assert ctx["batch_id"] == "b"
