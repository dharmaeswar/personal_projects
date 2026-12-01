"""Bronze ingest: load source CSVs into the warehouse (SQLite, mirroring
BigQuery) and stitch multiple sources together.

Mirrors the GCP operations named in the comments: a DataProc PySpark job
would do the same dedupe / quarantine steps on a cluster; here they run
locally so the pipeline is reproducible without a cloud account.
"""
import csv
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

TABLES = {
    "customers": ["customer_id", "email", "first_name", "last_name",
                  "state", "signup_date", "channel"],
    "products": ["product_id", "sku", "name", "category", "department", "price"],
    "orders": ["order_id", "customer_id", "product_id", "quantity",
               "unit_price", "order_ts", "channel", "store_id", "status"],
    "clicks": ["event_id", "customer_id", "session_id", "event_type",
               "product_id", "event_ts", "device"],
    "inventory": ["product_id", "store_id", "on_hand", "snapshot_ts"],
}

WATERMARK_HOURS = 2


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def load_bronze(conn, data_dir):
    """Load every source CSV into bronze_<name> exactly as received.

    Mirrors: BigQuery load jobs from Cloud Storage (one per source).
    Returns raw row counts per table.
    """
    counts = {}
    for name, cols in TABLES.items():
        conn.execute(f"DROP TABLE IF EXISTS bronze_{name}")
        coldef = ", ".join(f"{c} TEXT" for c in cols)
        conn.execute(f"CREATE TABLE bronze_{name} ({coldef})")
        with open(Path(data_dir) / f"{name}.csv", newline="") as f:
            rows = list(csv.DictReader(f))
        conn.executemany(
            f"INSERT INTO bronze_{name} VALUES ({','.join('?' * len(cols))})",
            [[r[c] for c in cols] for r in rows])
        counts[name] = len(rows)
    conn.commit()
    return counts


def dedupe_orders(conn):
    """Keep the latest row per order_id (PySpark: dropDuplicates + window).

    Returns (kept, duplicates_removed).
    """
    conn.execute("DROP TABLE IF EXISTS stg_orders_deduped")
    conn.execute("""CREATE TABLE stg_orders_deduped AS
        SELECT * FROM bronze_orders o
        WHERE o.order_ts = (SELECT MAX(order_ts) FROM bronze_orders
                            WHERE order_id = o.order_id)""")
    kept = conn.execute("SELECT COUNT(*) FROM stg_orders_deduped").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM bronze_orders").fetchone()[0]
    conn.commit()
    return kept, total - kept


def dedupe_clicks(conn):
    conn.execute("DROP TABLE IF EXISTS stg_clicks_deduped")
    conn.execute("""CREATE TABLE stg_clicks_deduped AS
        SELECT * FROM bronze_clicks c
        WHERE c.rowid = (SELECT MIN(rowid) FROM bronze_clicks
                         WHERE event_id = c.event_id)""")
    kept = conn.execute("SELECT COUNT(*) FROM stg_clicks_deduped").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM bronze_clicks").fetchone()[0]
    conn.commit()
    return kept, total - kept


def quarantine_orders(conn):
    """Move invalid orders to quarantine: bad quantity, unknown customer
    or unknown product. Returns the quarantine count."""
    conn.execute("DROP TABLE IF EXISTS quarantine_orders")
    conn.execute("""CREATE TABLE quarantine_orders AS
        SELECT o.*, 'bad_quantity' AS reason FROM stg_orders_deduped o
        WHERE CAST(o.quantity AS INTEGER) <= 0
        UNION ALL
        SELECT o.*, 'unknown_customer' FROM stg_orders_deduped o
        WHERE CAST(o.quantity AS INTEGER) > 0
          AND o.customer_id NOT IN (SELECT customer_id FROM bronze_customers)
        UNION ALL
        SELECT o.*, 'unknown_product' FROM stg_orders_deduped o
        WHERE CAST(o.quantity AS INTEGER) > 0
          AND o.customer_id IN (SELECT customer_id FROM bronze_customers)
          AND o.product_id NOT IN (SELECT product_id FROM bronze_products)""")
    n = conn.execute("SELECT COUNT(*) FROM quarantine_orders").fetchone()[0]
    conn.commit()
    return n


def quarantine_clicks(conn):
    conn.execute("DROP TABLE IF EXISTS quarantine_clicks")
    conn.execute("""CREATE TABLE quarantine_clicks AS
        SELECT c.*, 'unknown_product' AS reason FROM stg_clicks_deduped c
        WHERE c.product_id NOT IN (SELECT product_id FROM bronze_products)""")
    n = conn.execute("SELECT COUNT(*) FROM quarantine_clicks").fetchone()[0]
    conn.commit()
    return n


def stream_clicks(conn, micro_batches=4):
    """Streaming ingest: process deduped clicks in arrival (file) order in
    micro-batches, applying a 2-hour event-time watermark.

    Mirrors: a Dataflow / Dataproc streaming job with event-time watermark.
    An event is late when its event_ts is older than
    (max event_ts seen so far - 2 hours). Late events land in
    late_clicks instead of silver; they are counted, never silently lost.
    Returns (accepted, late).
    """
    rows = conn.execute(
        "SELECT * FROM stg_clicks_deduped ORDER BY rowid").fetchall()
    cols = [d[0] for d in conn.execute(
        "SELECT * FROM stg_clicks_deduped LIMIT 0").description]
    ts_idx = cols.index("event_ts")
    conn.execute("DROP TABLE IF EXISTS silver_clicks_stream")
    conn.execute(f"CREATE TABLE silver_clicks_stream ({', '.join(c + ' TEXT' for c in cols)})")
    conn.execute("DROP TABLE IF EXISTS late_clicks")
    conn.execute(f"CREATE TABLE late_clicks ({', '.join(c + ' TEXT' for c in cols)})")
    accepted, late = 0, 0
    max_seen = None
    batch = max(1, len(rows) // micro_batches)
    for start in range(0, len(rows), batch):
        for r in rows[start:start + batch]:
            ts = datetime.fromisoformat(r[ts_idx])
            if max_seen is None or ts > max_seen:
                max_seen = ts
            watermark = max_seen - timedelta(hours=WATERMARK_HOURS)
            if ts < watermark:
                conn.execute("INSERT INTO late_clicks VALUES (%s)"
                             % ",".join("?" * len(cols)), r)
                late += 1
            else:
                conn.execute("INSERT INTO silver_clicks_stream VALUES (%s)"
                             % ",".join("?" * len(cols)), r)
                accepted += 1
    conn.commit()
    return accepted, late
