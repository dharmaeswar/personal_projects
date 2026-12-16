"""Tests for afe_data.batch_integration (SQL batch / merge / CI gate)."""
from afe_data.batch_integration import (
    account_lookup_plan, ci_gate, connect, demo_rows, reconcile, run_batch,
)


def _row(pid, acct="ACCT-1", qty=10, price=100.0, as_of="2026-12-16"):
    return {"position_id": pid, "account": acct, "asset_class": "Bond",
            "quantity": qty, "price": price, "as_of": as_of}


def test_demo_batch_merges_good_and_quarantines_bad():
    conn = connect()
    res = run_batch(conn, "B1", demo_rows())
    assert res.staged == 3 and res.merged == 3 and res.quarantined == 2
    reasons = {r[0] for r in conn.execute("SELECT reason FROM quarantine")}
    assert reasons == {"non-positive price", "missing quantity/price"}


def test_market_value_computed_in_merge():
    conn = connect()
    run_batch(conn, "B1", [_row("P-1", qty=1000, price=101.5)])
    mv = conn.execute(
        "SELECT market_value FROM dim_position WHERE position_id='P-1'"
    ).fetchone()[0]
    assert mv == 101500.0


def test_rerun_same_batch_is_idempotent_noop():
    conn = connect()
    run_batch(conn, "B1", demo_rows())
    again = run_batch(conn, "B1", demo_rows())
    assert again.already_ran is True
    assert conn.execute("SELECT COUNT(*) FROM dim_position").fetchone()[0] == 3


def test_merge_updates_existing_position():
    conn = connect()
    run_batch(conn, "B1", [_row("P-1", price=100.0)])
    run_batch(conn, "B2", [_row("P-1", price=110.0, as_of="2026-12-17")])
    price, batch = conn.execute(
        "SELECT price, batch_id FROM dim_position WHERE position_id='P-1'"
    ).fetchone()
    assert (price, batch) == (110.0, "B2")


def test_stale_batch_does_not_overwrite_newer_row():
    conn = connect()
    run_batch(conn, "B2", [_row("P-1", price=110.0, as_of="2026-12-17")])
    run_batch(conn, "B1", [_row("P-1", price=90.0, as_of="2026-12-16")])
    price = conn.execute(
        "SELECT price FROM dim_position WHERE position_id='P-1'"
    ).fetchone()[0]
    assert price == 110.0


def test_reconcile_cte_window_query():
    conn = connect()
    run_batch(conn, "B1", demo_rows())
    recon = reconcile(conn)
    assert [r["account"] for r in recon] == ["ACCT-2", "ACCT-1"]
    assert recon[0]["position_id"] == "P-3"
    assert abs(sum(r["pct_of_total"] for r in recon) - 100.0) < 0.1


def test_account_lookup_uses_index_not_scan():
    conn = connect()
    run_batch(conn, "B1", demo_rows())
    plan = account_lookup_plan(conn)
    assert "ix_position_account_asof" in plan
    assert "SCAN dim_position" not in plan


def test_ci_gate_passes_clean_batch_and_fails_dirty_one():
    conn = connect()
    clean = run_batch(conn, "B1", [_row(f"P-{i}") for i in range(8)])
    assert ci_gate(clean)["passed"] is True
    dirty = run_batch(conn, "B2", demo_rows())  # 2 of 5 quarantined
    gate = ci_gate(dirty)
    assert gate["passed"] is False
    assert gate["checks"]["quarantine_ratio_ok"] is False


def test_missing_account_quarantined():
    conn = connect()
    res = run_batch(conn, "B1", [_row("P-9", acct="")])
    assert res.quarantined == 1 and res.merged == 0


def test_batch_run_audit_row_written():
    conn = connect()
    run_batch(conn, "B1", demo_rows())
    row = conn.execute(
        "SELECT staged, merged, quarantined, status FROM batch_run "
        "WHERE batch_id='B1'").fetchone()
    assert row == (3, 3, 2, "complete")
