"""Partitioned warehouse sink and search-index documents for telemetry.

The sink mirrors a cloud warehouse layout: window aggregates land in
a SQLite table partitioned by event date (one table per date, like a
date-partitioned BigQuery table), with an idempotent load keyed on
(device, interface, window) so a re-run never double-counts. The
search side emits Elasticsearch-style JSON documents — plain dicts,
never sent to a real cluster — so the same aggregates are queryable
by device and time range. No real warehouse or search service is
called.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from .transforms import WindowAggregate

TABLE_PREFIX = "telemetry_windows_"


def table_for(window_start: int) -> str:
    day = datetime.fromtimestamp(window_start, tz=timezone.utc).strftime("%Y%m%d")
    return f"{TABLE_PREFIX}{day}"


def load_windows(conn: sqlite3.Connection,
                 windows: list[WindowAggregate]) -> dict[str, int]:
    """Load aggregates idempotently; returns rows written per table."""
    written: dict[str, int] = {}
    for window in windows:
        table = table_for(window.window_start)
        conn.execute(
            f"""CREATE TABLE IF NOT EXISTS {table} (
                device_id TEXT, interface TEXT, window_start INTEGER,
                readings INTEGER, bytes_in_rate REAL, bytes_out_rate REAL,
                total_errors INTEGER, total_drops INTEGER,
                max_cpu_pct REAL, counter_resets INTEGER,
                PRIMARY KEY (device_id, interface, window_start))""")
        cur = conn.execute(
            f"""INSERT OR REPLACE INTO {table}
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (window.device_id, window.interface, window.window_start,
             window.readings, window.bytes_in_rate, window.bytes_out_rate,
             window.total_errors, window.total_drops, window.max_cpu_pct,
             window.counter_resets))
        written[table] = written.get(table, 0) + cur.rowcount
    conn.commit()
    return written


def index_documents(windows: list[WindowAggregate]) -> list[dict]:
    """Elasticsearch-style documents for the same aggregates.

    Each document carries the fields an operator would filter on —
    device, interface, window — plus the rates and error counts, so a
    dashboard can query "errors by device in the last hour" without
    touching the warehouse.
    """
    docs = []
    for window in windows:
        docs.append({
            "_index": "telemetry-windows",
            "_id": f"{window.device_id}-{window.interface}-{window.window_start}",
            "device_id": window.device_id,
            "interface": window.interface,
            "window_start": window.window_start,
            "readings": window.readings,
            "bytes_in_rate": window.bytes_in_rate,
            "bytes_out_rate": window.bytes_out_rate,
            "total_errors": window.total_errors,
            "total_drops": window.total_drops,
            "max_cpu_pct": window.max_cpu_pct,
            "counter_resets": window.counter_resets,
        })
    return docs


def index_documents_json(windows: list[WindowAggregate]) -> str:
    return json.dumps(index_documents(windows), indent=2, sort_keys=True)
