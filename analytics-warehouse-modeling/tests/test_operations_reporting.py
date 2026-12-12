import sqlite3

from src.operations_reporting import (
    SNOWFLAKE_MERGE_SQL, build_mart, reconcile, reporting_queries,
    run_demo, seed_sailings, validate,
)


def test_quarantine_catches_each_planted_break():
    clean, quarantined = validate(seed_sailings())
    reasons = {q["sailing_id"]: q["quarantine_reason"] for q in quarantined}
    assert len(clean) == 120 and len(quarantined) == 5
    assert "outside" in reasons["SAIL-BAD1"]
    assert "negative" in reasons["SAIL-BAD2"]
    assert "invalid" in reasons["SAIL-BAD3"]
    assert "missing" in reasons["SAIL-BAD4"]


def test_duplicate_extract_quarantined_not_double_loaded():
    clean, quarantined = validate(seed_sailings())
    assert any(q["quarantine_reason"] == "duplicate sailing_id"
               for q in quarantined)
    assert len({r["sailing_id"] for r in clean}) == len(clean)


def test_mart_load_is_idempotent():
    clean, _ = validate(seed_sailings())
    conn = sqlite3.connect(":memory:")
    assert build_mart(conn, clean) == 120
    assert build_mart(conn, clean) == 0  # re-run inserts nothing new


def test_occupancy_and_revenue_per_guest_math():
    clean, _ = validate(seed_sailings())
    conn = sqlite3.connect(":memory:")
    build_mart(conn, clean)
    row = conn.execute(
        "SELECT capacity, guests_aboard, occupancy_pct, "
        "onboard_revenue_usd, revenue_per_guest_usd "
        "FROM mart_sailing_operations LIMIT 1").fetchone()
    assert abs(row[2] - row[1] * 100.0 / row[0]) < 1e-9
    assert abs(row[4] - row[3] / row[1]) < 1e-9


def test_reporting_and_reconciliation_agree():
    demo = run_demo()
    assert demo["reconciliation"]["passed"] is True
    assert demo["report"]["totals"]["sailings"] == 120
    assert sum(r["sailings"] for r in demo["report"]["by_itinerary"]) == 120
    assert all(0 < r["avg_occupancy_pct"] <= 100
               for r in demo["report"]["by_itinerary"])


def test_snowflake_merge_sql_shape():
    sql = SNOWFLAKE_MERGE_SQL.upper()
    assert sql.startswith("MERGE INTO MART_SAILING_OPERATIONS")
    assert "WHEN MATCHED THEN UPDATE" in sql
    assert "WHEN NOT MATCHED THEN INSERT" in sql
    assert "OCCUPANCY_PCT" in sql
