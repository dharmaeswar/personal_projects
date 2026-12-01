"""Cost optimizer: "optimize the pipelines run time and lower the cost
on slots/storage consumption" (JD preferred qualification).

BigQuery charges by bytes scanned (slots) and bytes stored. This module
measures the real warehouse, then models the two levers the JD names —
partitioning and clustering — against the queries the pipeline actually
runs, and reports the saving in plain numbers.

Model assumptions (stated, not hidden): one slot-second scans 100 MB;
storage is billed at $0.020 per GB per month. Both are planning
assumptions for the report, not a cloud bill.
"""
import json
import sqlite3

BYTES_PER_SLOT_SECOND = 100 * 1024 * 1024
STORAGE_PRICE_PER_GB_MONTH = 0.020


def table_bytes(conn, table):
    """Approximate stored bytes from SQLite page usage."""
    page_count = conn.execute("PRAGMA page_count").fetchone()[0]
    page_size = conn.execute("PRAGMA page_size").fetchone()[0]
    total_rows = conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        " AND name NOT LIKE 'sqlite_%'").fetchone()[0]
    rows = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    all_rows = sum(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                   for t in [r[0] for r in conn.execute(
                       "SELECT name FROM sqlite_master WHERE type='table'"
                       " AND name NOT LIKE 'sqlite_%'")])
    if all_rows == 0:
        return 0
    return int(page_count * page_size * rows / all_rows)


def analyze(conn):
    """Build the cost report from the live warehouse."""
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
        " AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    storage = {}
    total_bytes = 0
    for t in tables:
        b = table_bytes(conn, t)
        storage[t] = {"bytes": b,
                      "gb": round(b / (1024 ** 3), 6),
                      "rows": conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]}
        total_bytes += b

    # Query model: the daily revenue report scans fct_orders. Unpartitioned
    # it scans the whole table; partitioned by order_date it scans 1 day
    # out of the 30-day window; clustered by category it scans only the
    # requested categories (8 categories, a typical query touches 2).
    fct = storage["fct_orders"]["bytes"]
    days = conn.execute(
        "SELECT COUNT(DISTINCT order_date) FROM fct_orders").fetchone()[0] or 1
    unpartitioned_scan = fct
    partitioned_scan = fct / days
    clustered_scan = partitioned_scan * (2 / 8)
    recs = [
        f"Partition fct_orders by order_date: daily report scans "
        f"{partitioned_scan:,.0f} bytes instead of {unpartitioned_scan:,.0f}"
        f" ({100 * (1 - partitioned_scan / unpartitioned_scan):.1f}% less).",
        "Cluster fct_orders by category: a 2-category daily report scans "
        f"{clustered_scan:,.0f} bytes "
        f"({100 * (1 - clustered_scan / unpartitioned_scan):.1f}% less than unpartitioned).",
        "Drop the raw bronze_clicks duplicates at ingest: dedupe already "
        "removes re-delivered events before they reach silver, so storage "
        "and every downstream scan stay smaller.",
    ]
    return {
        "storage": storage,
        "total_bytes": total_bytes,
        "total_gb": round(total_bytes / (1024 ** 3), 6),
        "storage_cost_usd_per_month": round(
            total_bytes / (1024 ** 3) * STORAGE_PRICE_PER_GB_MONTH, 4),
        "query_model": {
            "daily_report_unpartitioned_scan_bytes": int(unpartitioned_scan),
            "daily_report_partitioned_scan_bytes": int(partitioned_scan),
            "daily_report_clustered_scan_bytes": int(clustered_scan),
            "partitioned_saving_pct": round(
                100 * (1 - partitioned_scan / unpartitioned_scan), 1),
            "clustered_saving_pct": round(
                100 * (1 - clustered_scan / unpartitioned_scan), 1),
            "unpartitioned_slot_seconds": round(
                unpartitioned_scan / BYTES_PER_SLOT_SECOND, 4),
            "clustered_slot_seconds": round(
                clustered_scan / BYTES_PER_SLOT_SECOND, 4),
        },
        "recommendations": recs,
    }


def write_report(conn, out_path):
    report = analyze(conn)
    with open(out_path, "w") as f:
        json.dump(report, f, indent=2)
    return report
