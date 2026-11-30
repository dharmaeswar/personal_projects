"""Warehouse tests: SCD2 history, grain, idempotency, FK integrity."""
from gtm_analytics.warehouse import LOAD_DATE, build_dimensions, build_facts


def test_dimensions_loaded(conn):
    assert conn.execute("SELECT COUNT(*) FROM dim_account WHERE is_current = 1").fetchone()[0] == 5
    assert conn.execute("SELECT COUNT(*) FROM dim_opportunity WHERE is_current = 1").fetchone()[0] == 8
    assert conn.execute("SELECT COUNT(*) FROM dim_date").fetchone()[0] >= 10


def test_fact_pipeline_grain(conn):
    rows = conn.execute("SELECT COUNT(*) FROM fact_pipeline").fetchone()[0]
    assert rows == 8  # one row per opportunity at the load date
    open_total = conn.execute(
        "SELECT SUM(amount_usd) FROM fact_pipeline WHERE is_open = 1").fetchone()[0]
    # open = all except Closed Won (240k + 480k) and Closed Lost (42k)
    assert open_total == 120000 + 85000 + 150000 + 96000 + 38000


def test_fact_revenue_only_paid(conn):
    rows = conn.execute("SELECT period, SUM(amount_usd) FROM fact_revenue GROUP BY period").fetchall()
    assert dict(rows) == {"2026-10": 60000.0, "2026-11": 67083.33}


def test_scd2_stage_change_closes_old_row(conn):
    # Re-stage OPP-2003 as Negotiation and rebuild: old Proposal row closes.
    conn.execute("UPDATE stg_opportunity SET stage = 'Negotiation' WHERE opportunity_id = 'OPP-2003'")
    account_keys, opp_keys = build_dimensions(conn)
    build_facts(conn, account_keys, opp_keys)
    rows = conn.execute(
        "SELECT stage, is_current FROM dim_opportunity WHERE opportunity_id = 'OPP-2003' "
        "ORDER BY opportunity_key").fetchall()
    assert rows == [("Proposal", 0), ("Negotiation", 1)]
    # Fact still has one row per opportunity at the load date.
    assert conn.execute("SELECT COUNT(*) FROM fact_pipeline").fetchone()[0] == 8


def test_rerun_is_idempotent(conn):
    account_keys, opp_keys = build_dimensions(conn)
    build_facts(conn, account_keys, opp_keys)
    assert conn.execute("SELECT COUNT(*) FROM fact_pipeline").fetchone()[0] == 8
    assert conn.execute("SELECT COUNT(*) FROM dim_opportunity WHERE is_current = 1").fetchone()[0] == 8
    assert conn.execute("SELECT COUNT(*) FROM fact_revenue").fetchone()[0] == 5


def test_no_orphan_facts(conn):
    orphans = conn.execute(
        "SELECT COUNT(*) FROM fact_pipeline f LEFT JOIN dim_account a "
        "ON a.account_key = f.account_key WHERE a.account_key IS NULL").fetchone()[0]
    assert orphans == 0
