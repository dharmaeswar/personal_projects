"""Operations data engineering and reporting layer.

Added Dec 12, 2026 for a cruise-operations Data Engineer role: the
posting asks for ETL/ELT and BI reporting over operations data in
SQL/Python/Snowflake. This module models that shape on synthetic,
seeded sailing records: raw operational extracts (ship, itinerary,
sailing date, capacity, guests aboard, onboard revenue) are
contract-validated, bad rows are quarantined with reasons, clean rows
load idempotently into a dimensional mart (one row per sailing), and
reporting queries produce occupancy and revenue-per-guest metrics
with source-to-mart reconciliation.

Honest limits: all data is synthetic; no real cruise, guest or
company data is used. The runnable pipeline uses SQLite as a stand-in
for Snowflake; SNOWFLAKE_MERGE_SQL below is the production-shaped
Snowflake MERGE for the same load and is checked structurally by the
tests, not executed against a Snowflake account. No MicroStrategy
(or other BI-tool) connection is claimed -- the mart is a validated
reporting dataset a BI tool would consume.
"""
from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta

SNOWFLAKE_MERGE_SQL = """
MERGE INTO mart_sailing_operations AS tgt
USING staging_sailing_operations AS src
  ON tgt.sailing_id = src.sailing_id
WHEN MATCHED THEN UPDATE SET
  guests_aboard = src.guests_aboard,
  onboard_revenue_usd = src.onboard_revenue_usd,
  occupancy_pct = src.guests_aboard * 100.0 / src.capacity
WHEN NOT MATCHED THEN INSERT
  (sailing_id, ship_code, itinerary_code, sailing_date, capacity,
   guests_aboard, onboard_revenue_usd, occupancy_pct)
  VALUES (src.sailing_id, src.ship_code, src.itinerary_code,
          src.sailing_date, src.capacity, src.guests_aboard,
          src.onboard_revenue_usd,
          src.guests_aboard * 100.0 / src.capacity);
""".strip()

REQUIRED = ("sailing_id", "ship_code", "itinerary_code", "sailing_date",
            "capacity", "guests_aboard", "onboard_revenue_usd")


def seed_sailings(n: int = 120, seed: int = 12) -> list[dict]:
    """Deterministic synthetic sailing extracts, incl. planted bad rows."""
    rng = random.Random(seed)
    ships = ["SHIP-A", "SHIP-B", "SHIP-C"]
    itineraries = ["CARIB-7", "BAHAMAS-4", "ALASKA-7", "MED-10"]
    start = date(2026, 11, 1)
    rows = []
    for i in range(n):
        capacity = rng.choice([2400, 3600, 4000])
        guests = int(capacity * rng.uniform(0.72, 0.99))
        rows.append({
            "sailing_id": f"SAIL-{i:04d}",
            "ship_code": rng.choice(ships),
            "itinerary_code": rng.choice(itineraries),
            "sailing_date": (start + timedelta(days=rng.randrange(40))).isoformat(),
            "capacity": capacity,
            "guests_aboard": guests,
            "onboard_revenue_usd": round(guests * rng.uniform(180, 420), 2),
        })
    # Planted contract breaks, one per rule, so quarantine is exercised.
    rows.append({**rows[0], "sailing_id": "SAIL-BAD1", "guests_aboard": 99999})
    rows.append({**rows[1], "sailing_id": "SAIL-BAD2", "onboard_revenue_usd": -5.0})
    rows.append({**rows[2], "sailing_id": "SAIL-BAD3", "sailing_date": "not-a-date"})
    rows.append({k: v for k, v in rows[3].items() if k != "ship_code"} |
                {"sailing_id": "SAIL-BAD4"})
    rows.append(dict(rows[4]))  # duplicate sailing_id, re-delivered extract
    return rows


def validate(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split extracts into (clean, quarantined-with-reason)."""
    clean, quarantined, seen = [], [], set()
    for row in rows:
        reason = None
        missing = [k for k in REQUIRED if row.get(k) in (None, "")]
        if missing:
            reason = f"missing fields: {','.join(missing)}"
        elif row["sailing_id"] in seen:
            reason = "duplicate sailing_id"
        else:
            try:
                date.fromisoformat(row["sailing_date"])
            except ValueError:
                reason = "invalid sailing_date"
            else:
                if row["capacity"] <= 0:
                    reason = "capacity must be positive"
                elif not 0 <= row["guests_aboard"] <= row["capacity"]:
                    reason = "guests_aboard outside 0..capacity"
                elif row["onboard_revenue_usd"] < 0:
                    reason = "negative onboard_revenue_usd"
        if reason:
            quarantined.append({**row, "quarantine_reason": reason})
        else:
            seen.add(row["sailing_id"])
            clean.append(row)
    return clean, quarantined


def build_mart(conn: sqlite3.Connection, clean: list[dict]) -> int:
    """Idempotent ELT load into mart_sailing_operations; returns rows loaded."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS mart_sailing_operations (
            sailing_id TEXT PRIMARY KEY, ship_code TEXT, itinerary_code TEXT,
            sailing_date TEXT, capacity INTEGER, guests_aboard INTEGER,
            onboard_revenue_usd REAL, occupancy_pct REAL,
            revenue_per_guest_usd REAL)""")
    before = conn.execute(
        "SELECT COUNT(*) FROM mart_sailing_operations").fetchone()[0]
    conn.executemany("""
        INSERT OR REPLACE INTO mart_sailing_operations VALUES
        (:sailing_id, :ship_code, :itinerary_code, :sailing_date, :capacity,
         :guests_aboard, :onboard_revenue_usd,
         :guests_aboard * 100.0 / :capacity,
         :onboard_revenue_usd / NULLIF(:guests_aboard, 0))""", clean)
    conn.commit()
    after = conn.execute(
        "SELECT COUNT(*) FROM mart_sailing_operations").fetchone()[0]
    return after - before


def reporting_queries(conn: sqlite3.Connection) -> dict:
    """BI reporting aggregates over the mart only."""
    conn.row_factory = sqlite3.Row
    by_itinerary = [dict(r) for r in conn.execute("""
        SELECT itinerary_code, COUNT(*) AS sailings,
               ROUND(AVG(occupancy_pct), 2) AS avg_occupancy_pct,
               ROUND(SUM(onboard_revenue_usd), 2) AS total_revenue_usd,
               ROUND(AVG(revenue_per_guest_usd), 2) AS avg_revenue_per_guest
        FROM mart_sailing_operations GROUP BY itinerary_code
        ORDER BY itinerary_code""")]
    totals = dict(conn.execute("""
        SELECT COUNT(*) AS sailings, SUM(guests_aboard) AS guests,
               ROUND(SUM(onboard_revenue_usd), 2) AS revenue_usd
        FROM mart_sailing_operations""").fetchone())
    return {"by_itinerary": by_itinerary, "totals": totals}


def reconcile(clean: list[dict], conn: sqlite3.Connection) -> dict:
    """Source-to-mart reconciliation: counts and revenue must agree."""
    mart_rows, mart_revenue = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(onboard_revenue_usd), 0) "
        "FROM mart_sailing_operations").fetchone()
    source_revenue = round(sum(r["onboard_revenue_usd"] for r in clean), 2)
    return {
        "source_rows": len(clean), "mart_rows": mart_rows,
        "source_revenue_usd": source_revenue,
        "mart_revenue_usd": round(mart_revenue, 2),
        "passed": len(clean) == mart_rows
                  and abs(source_revenue - round(mart_revenue, 2)) < 0.01,
    }


def run_demo() -> dict:
    rows = seed_sailings()
    clean, quarantined = validate(rows)
    conn = sqlite3.connect(":memory:")
    loaded = build_mart(conn, clean)
    report = reporting_queries(conn)
    recon = reconcile(clean, conn)
    return {"extract_rows": len(rows), "clean": len(clean),
            "quarantined": len(quarantined), "loaded": loaded,
            "report": report, "reconciliation": recon}
