"""Layered models: staging dedupe, incremental intermediate, marts."""


def test_staging_dedupes(conn):
    assert conn.execute("SELECT COUNT(*) FROM stg_policies").fetchone()[0] == 120
    assert conn.execute("SELECT COUNT(*) FROM stg_claims").fetchone()[0] == 43
    raw = conn.execute("SELECT COUNT(*) FROM src_premiums").fetchone()[0]
    staged = conn.execute("SELECT COUNT(*) FROM stg_premiums").fetchone()[0]
    assert staged == raw  # dedupe keeps every premium_id once


def test_intermediate_grain_unique(conn):
    dups = conn.execute("""
        SELECT COUNT(*) FROM (
            SELECT policy_id, premium_month FROM int_policy_monthly
            GROUP BY policy_id, premium_month HAVING COUNT(*) > 1)""").fetchone()[0]
    assert dups == 0
    rows = conn.execute("SELECT COUNT(*) FROM int_policy_monthly").fetchone()[0]
    assert rows > 500


def test_intermediate_excludes_bad_premiums(conn):
    bad = conn.execute("""
        SELECT COUNT(*) FROM int_policy_monthly
        WHERE amount_paid > amount_due OR amount_due < 0""").fetchone()[0]
    assert bad == 0


def test_mart_row_counts(conn):
    assert conn.execute("SELECT COUNT(*) FROM mart_persistency").fetchone()[0] == 9
    assert conn.execute("SELECT COUNT(*) FROM mart_claims_experience").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM mart_agent_production").fetchone()[0] == 8


def test_mart_rates_in_range(conn):
    for table in ("mart_persistency", "mart_claims_experience",
                  "mart_agent_production"):
        col = ("persistency_rate" if table != "mart_claims_experience"
               else "claims_ratio")
        bad = conn.execute(f"""
            SELECT COUNT(*) FROM {table}
            WHERE {col} IS NOT NULL AND ({col} < 0 OR {col} > 1)""").fetchone()[0]
        assert bad == 0


def test_mart_reconciles_to_staging(conn):
    issued = conn.execute(
        "SELECT SUM(policies_issued) FROM mart_persistency").fetchone()[0]
    staged = conn.execute("SELECT COUNT(*) FROM stg_policies").fetchone()[0]
    assert issued == staged
    paid = conn.execute(
        "SELECT SUM(amount_paid) FROM int_policy_monthly").fetchone()[0]
    collected = conn.execute(
        "SELECT SUM(premiums_collected) FROM mart_claims_experience").fetchone()[0]
    assert abs(paid - collected) < 0.01


def test_incremental_rerun_inserts_zero(conn):
    from src import models
    from pathlib import Path
    before = conn.execute("SELECT COUNT(*) FROM int_policy_monthly").fetchone()[0]
    added, watermark = models.run_model(
        conn, Path(__file__).resolve().parent.parent, "int_policy_monthly")
    after = conn.execute("SELECT COUNT(*) FROM int_policy_monthly").fetchone()[0]
    assert added == 0
    assert before == after
