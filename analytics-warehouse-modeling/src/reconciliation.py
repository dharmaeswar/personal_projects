"""Source-to-target reconciliation, audit log, and lineage manifest.

Added Dec 4, 2026 for the Charles Schwab STS Insights Data Engineer
role (Req 2026-132097): the posting asks for reconciling production
results, audit / lineage / recovery controls, exception handling, and
restartability. This module adds exactly those controls on top of the
existing load + quality checks, without changing the star schema:

- reconcile_source_to_target: independently re-validates the source
  batch (contracts only), counts the rows that should have loaded, and
  compares row count + total cost against the facts stamped with this
  batch_id. A mismatch means rows were lost or duplicated in the load.
- reconcile_marts: the gold marts must tie back to the fact table —
  mart cost totals vs fact cost total, so a dashboard can never show
  a number the warehouse does not contain.
- audit_log: every load step writes one row (batch, step, status,
  rows affected, details) so a failed or partial run can be traced
  and restarted from the last good step.
- build_lineage_manifest: per-table row counts + watermark for the
  batch, so any downstream consumer can see exactly which load
  produced the data it reads.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from .contracts import validate_batch

AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id      TEXT NOT NULL,
    step          TEXT NOT NULL,
    status        TEXT NOT NULL,  -- PASS / FAIL / INFO
    rows_affected INTEGER NOT NULL,
    details       TEXT NOT NULL,
    recorded_at   TEXT NOT NULL   -- UTC ISO timestamp
);
CREATE INDEX IF NOT EXISTS idx_audit_batch ON audit_log(batch_id);
"""

LINEAGE_TABLES = (
    "dim_date",
    "dim_service",
    "dim_account",
    "dim_region",
    "fact_service_usage",
    "mart_service_adoption",
    "mart_cost_by_tier",
    "mart_data_quality",
    "audit_log",
)


def init_audit_log(conn: sqlite3.Connection) -> None:
    conn.executescript(AUDIT_DDL)
    conn.commit()


def write_audit(conn: sqlite3.Connection, batch_id: str, step: str,
                status: str, rows_affected: int, details: str) -> int:
    """Append one audit row; returns its audit_id."""
    cur = conn.execute(
        "INSERT INTO audit_log (batch_id, step, status, rows_affected,"
        " details, recorded_at) VALUES (?, ?, ?, ?, ?, ?)",
        (batch_id, step, status, rows_affected, details,
         datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    return cur.lastrowid


def _loadable_events(conn: sqlite3.Connection,
                     events: list[dict]) -> list[dict]:
    """Valid events whose account + region exist in the dimensions.

    Mirrors the loader's rule: an event naming an unknown account or
    region is quarantined, never loaded with a made-up dimension.
    Recomputed here independently of the loader so the reconciliation
    is a real second opinion, not a copy of the load summary.
    """
    valid, _ = validate_batch("service_usage_events", events)
    accounts = {r["account_id"] for r in
                conn.execute("SELECT account_id FROM dim_account")}
    regions = {r["region_code"] for r in
               conn.execute("SELECT region_code FROM dim_region")}
    return [e for e in valid
            if e["account_id"] in accounts and e["region_code"] in regions]


def reconcile_source_to_target(conn: sqlite3.Connection,
                               events: list[dict],
                               batch_id: str) -> dict:
    """Compare the source batch against the facts it should have made.

    Expected rows/cost come from the source feed itself; actual rows/
    cost come from fact_service_usage rows stamped with this batch_id.
    On a re-run of the same batch the facts already exist (idempotent
    load inserts 0 new rows), so the comparison still holds: the facts
    stamped with the batch are the facts the batch produced.
    """
    loadable = _loadable_events(conn, events)
    expected_rows = len(loadable)
    expected_cost = round(sum(e["cost_usd"] for e in loadable), 2)
    row = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(cost_usd), 0) AS total"
        " FROM fact_service_usage WHERE load_batch_id = ?",
        (batch_id,),
    ).fetchone()
    actual_rows = row["n"]
    actual_cost = round(row["total"], 2)
    passed = (actual_rows == expected_rows
              and abs(actual_cost - expected_cost) < 0.01)
    return {
        "name": "reconcile_source_to_target",
        "passed": passed,
        "details": (
            f"source loadable {expected_rows} rows / ${expected_cost:.2f}"
            f" vs fact {actual_rows} rows / ${actual_cost:.2f}"
            f" for batch {batch_id}"
        ),
        "expected_rows": expected_rows,
        "actual_rows": actual_rows,
        "expected_cost_usd": expected_cost,
        "actual_cost_usd": actual_cost,
    }


def reconcile_marts(conn: sqlite3.Connection) -> dict:
    """Mart totals must tie back to the fact table, to the cent."""
    fact_total = round(conn.execute(
        "SELECT COALESCE(SUM(cost_usd), 0) AS t FROM fact_service_usage"
    ).fetchone()["t"], 2)
    adoption_total = round(conn.execute(
        "SELECT COALESCE(SUM(total_cost_usd), 0) AS t"
        " FROM mart_service_adoption"
    ).fetchone()["t"], 2)
    tier_total = round(conn.execute(
        "SELECT COALESCE(SUM(total_cost_usd), 0) AS t"
        " FROM mart_cost_by_tier"
    ).fetchone()["t"], 2)
    passed = (abs(adoption_total - fact_total) < 0.01
              and abs(tier_total - fact_total) < 0.01)
    return {
        "name": "reconcile_marts_to_fact",
        "passed": passed,
        "details": (
            f"fact ${fact_total:.2f} vs adoption mart ${adoption_total:.2f}"
            f" vs tier mart ${tier_total:.2f}"
        ),
        "fact_cost_usd": fact_total,
        "adoption_mart_cost_usd": adoption_total,
        "tier_mart_cost_usd": tier_total,
    }


def build_lineage_manifest(conn: sqlite3.Connection,
                           batch_id: str) -> dict:
    """Per-table row counts + watermark for this batch."""
    counts = {}
    for table in LINEAGE_TABLES:
        try:
            counts[table] = conn.execute(
                f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
        except sqlite3.OperationalError:
            counts[table] = None  # table not built yet in this run
    watermark = {r["state_key"]: r["value"] for r in
                 conn.execute("SELECT state_key, value FROM load_state")}
    return {
        "batch_id": batch_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "table_row_counts": counts,
        "watermark": watermark,
    }
