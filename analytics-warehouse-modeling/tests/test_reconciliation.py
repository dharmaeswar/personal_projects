"""Reconciliation, audit log, and lineage tests."""
import sqlite3

import pytest

from src.loader import load_reference_data, load_usage_events
from src.marts import build_marts
from src.model import init_warehouse
from src.quality import run_all_checks
from src.reconciliation import (
    build_lineage_manifest,
    init_audit_log,
    reconcile_marts,
    reconcile_source_to_target,
    write_audit,
)
from test_warehouse import ACCOUNTS, REGIONS, _event


@pytest.fixture
def conn(tmp_path):
    c = init_warehouse(str(tmp_path / "test.db"))
    load_reference_data(c, ACCOUNTS, REGIONS)
    yield c
    c.close()


def test_reconcile_passes_on_clean_load(conn):
    events = [_event("E1"), _event("E2", date="2026-11-04", cost=8.4)]
    load_usage_events(conn, events, "b1")
    rec = reconcile_source_to_target(conn, events, "b1")
    assert rec["passed"] is True, rec
    assert rec["expected_rows"] == 2 and rec["actual_rows"] == 2
    assert rec["expected_cost_usd"] == pytest.approx(12.6)
    assert rec["actual_cost_usd"] == pytest.approx(12.6)


def test_reconcile_still_passes_on_idempotent_rerun(conn):
    events = [_event("E1"), _event("E2")]
    load_usage_events(conn, events, "b1")
    load_usage_events(conn, events, "b1")  # inserts 0 new facts
    rec = reconcile_source_to_target(conn, events, "b1")
    assert rec["passed"] is True, rec


def test_reconcile_fails_when_a_fact_row_is_lost(conn):
    events = [_event("E1"), _event("E2", cost=8.4)]
    load_usage_events(conn, events, "b1")
    conn.execute("DELETE FROM fact_service_usage WHERE event_id = 'E2'")
    conn.commit()
    rec = reconcile_source_to_target(conn, events, "b1")
    assert rec["passed"] is False
    assert rec["actual_rows"] == 1 and rec["expected_rows"] == 2


def test_reconcile_fails_when_a_fact_cost_is_changed(conn):
    events = [_event("E1"), _event("E2", cost=8.4)]
    load_usage_events(conn, events, "b1")
    conn.execute("UPDATE fact_service_usage SET cost_usd = 99.0 WHERE event_id = 'E2'")
    conn.commit()
    rec = reconcile_source_to_target(conn, events, "b1")
    assert rec["passed"] is False
    assert rec["actual_cost_usd"] == pytest.approx(103.2)


def test_reconcile_excludes_quarantined_events(conn):
    # Unknown account: quarantined, never loaded — reconciliation must
    # expect it NOT to be in the facts.
    events = [_event("E1"), _event("E2", account="ACCT-9999")]
    load_usage_events(conn, events, "b1")
    rec = reconcile_source_to_target(conn, events, "b1")
    assert rec["passed"] is True, rec
    assert rec["expected_rows"] == 1 and rec["actual_rows"] == 1


def test_reconcile_marts_tie_to_fact(conn):
    load_usage_events(conn, [_event("E1"), _event("E2", cost=8.4)], "b1")
    checks = run_all_checks(conn, run_date="2026-11-05")
    build_marts(conn, checks, "2026-11-05")
    rec = reconcile_marts(conn)
    assert rec["passed"] is True, rec
    assert rec["fact_cost_usd"] == pytest.approx(12.6)
    assert rec["adoption_mart_cost_usd"] == pytest.approx(12.6)
    assert rec["tier_mart_cost_usd"] == pytest.approx(12.6)


def test_reconcile_marts_fails_when_mart_is_stale(conn):
    load_usage_events(conn, [_event("E1")], "b1")
    checks = run_all_checks(conn, run_date="2026-11-05")
    build_marts(conn, checks, "2026-11-05")
    conn.execute("UPDATE mart_service_adoption SET total_cost_usd = 999.0")
    conn.commit()
    assert reconcile_marts(conn)["passed"] is False


def test_audit_log_records_steps_in_order(conn):
    init_audit_log(conn)
    write_audit(conn, "b1", "load_facts", "PASS", 2, "2 facts inserted")
    write_audit(conn, "b1", "reconcile", "PASS", 2, "source = fact")
    rows = conn.execute(
        "SELECT step, status FROM audit_log ORDER BY audit_id").fetchall()
    assert [(r["step"], r["status"]) for r in rows] == [
        ("load_facts", "PASS"), ("reconcile", "PASS")]
    assert conn.execute(
        "SELECT COUNT(*) n FROM audit_log WHERE batch_id='b1'").fetchone()["n"] == 2


def test_lineage_manifest_lists_tables_and_watermark(conn):
    load_usage_events(conn, [_event("E1", date="2026-11-03")], "batch-xyz")
    manifest = build_lineage_manifest(conn, "batch-xyz")
    assert manifest["batch_id"] == "batch-xyz"
    assert manifest["table_row_counts"]["fact_service_usage"] == 1
    assert manifest["table_row_counts"]["dim_account"] == 1
    assert manifest["watermark"]["last_batch_id"] == "batch-xyz"
    assert manifest["watermark"]["max_usage_date"] == "2026-11-03"
