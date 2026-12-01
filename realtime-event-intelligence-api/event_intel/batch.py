"""Batch pipeline over stored telemetry — the Spark-style batch counterpart
to the streaming windows in ``windowing.py``.

The streaming path scores events as they arrive; this module answers the
questions that need a full scan of what is already stored: per-source,
per-hour rollups (event count, mean and max severity, alert count,
critical count) that feed the API's summary views and backfill jobs.

The rollups table is keyed by (source_id, hour_start), so re-running a
backfill over the same window replaces the rows instead of double
counting them — a backfill is idempotent by construction.
"""

from __future__ import annotations

import sqlite3

ROLLUP_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS hourly_rollups (
    source_id TEXT NOT NULL,
    hour_start INTEGER NOT NULL,
    event_count INTEGER NOT NULL,
    mean_score REAL NOT NULL,
    max_score REAL NOT NULL,
    alert_count INTEGER NOT NULL,
    critical_count INTEGER NOT NULL,
    PRIMARY KEY (source_id, hour_start)
);
"""

# Severity at or above this is a "critical" event in the rollups.
CRITICAL_THRESHOLD = 70.0


def hour_bucket(received_at: float) -> int:
    """Floor an epoch timestamp to the start of its UTC hour."""
    return int(received_at // 3600) * 3600


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(ROLLUP_TABLE_SQL)
    conn.commit()


def compute_hourly_rollups(
    conn: sqlite3.Connection, start_ts: float, end_ts: float
) -> list[dict]:
    """Aggregate stored events in [start_ts, end_ts) by source and hour.

    Returns one row per (source_id, hour_start) with event_count,
    mean_score, max_score, alert_count (events that raised an alert) and
    critical_count (score >= 70). Rows with no events in the window
    produce no rollup row — an empty source-hour is absent, not zero.
    """
    ensure_tables(conn)
    rows = conn.execute(
        """
        SELECT e.source_id AS source_id,
               (CAST(e.received_at / 3600 AS INTEGER) * 3600) AS hour_start,
               COUNT(*) AS event_count,
               AVG(e.score) AS mean_score,
               MAX(e.score) AS max_score,
               SUM(CASE WHEN a.id IS NOT NULL THEN 1 ELSE 0 END) AS alert_count,
               SUM(CASE WHEN e.score >= ? THEN 1 ELSE 0 END) AS critical_count
          FROM events e
          LEFT JOIN alerts a ON a.event_id = e.id
         WHERE e.received_at >= ? AND e.received_at < ?
         GROUP BY e.source_id, hour_start
         ORDER BY e.source_id, hour_start
        """,
        (CRITICAL_THRESHOLD, start_ts, end_ts),
    ).fetchall()
    return [dict(r) for r in rows]


def write_rollups(conn: sqlite3.Connection, rollups: list[dict]) -> int:
    """Upsert rollup rows; re-running the same window replaces, never adds."""
    ensure_tables(conn)
    for row in rollups:
        conn.execute(
            """
            INSERT INTO hourly_rollups
                (source_id, hour_start, event_count, mean_score, max_score,
                 alert_count, critical_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_id, hour_start) DO UPDATE SET
                event_count = excluded.event_count,
                mean_score = excluded.mean_score,
                max_score = excluded.max_score,
                alert_count = excluded.alert_count,
                critical_count = excluded.critical_count
            """,
            (
                row["source_id"],
                row["hour_start"],
                row["event_count"],
                row["mean_score"],
                row["max_score"],
                row["alert_count"],
                row["critical_count"],
            ),
        )
    conn.commit()
    return len(rollups)


def backfill(conn: sqlite3.Connection, start_ts: float, end_ts: float) -> dict:
    """Recompute and store rollups for [start_ts, end_ts); returns a summary."""
    if end_ts <= start_ts:
        return {"window_start": start_ts, "window_end": end_ts, "rollups_written": 0}
    rollups = compute_hourly_rollups(conn, start_ts, end_ts)
    written = write_rollups(conn, rollups)
    return {
        "window_start": start_ts,
        "window_end": end_ts,
        "rollups_written": written,
        "sources": sorted({r["source_id"] for r in rollups}),
    }


def list_rollups(
    conn: sqlite3.Connection, source_id: str | None = None
) -> list[dict]:
    """Read stored rollups, optionally for one source, ordered by hour."""
    ensure_tables(conn)
    if source_id is None:
        rows = conn.execute(
            "SELECT * FROM hourly_rollups ORDER BY source_id, hour_start"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM hourly_rollups WHERE source_id = ?"
            " ORDER BY hour_start",
            (source_id,),
        ).fetchall()
    return [dict(r) for r in rows]
