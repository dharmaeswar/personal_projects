"""Ingest synthetic commercial feeds into SQLite staging tables.

Bad rows (unknown HCP, unknown product, bad date, negative duration or
samples) are quarantined with a reason, never silently loaded.
"""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS stg_products (
    product_id TEXT PRIMARY KEY, name TEXT, therapy TEXT, launch_year INTEGER);
CREATE TABLE IF NOT EXISTS stg_hcps (
    hcp_id TEXT PRIMARY KEY, name TEXT, specialty TEXT, territory TEXT, tier TEXT);
CREATE TABLE IF NOT EXISTS stg_calls (
    call_id TEXT PRIMARY KEY, hcp_id TEXT, product_id TEXT, call_date TEXT,
    duration_min INTEGER, samples_given INTEGER, follow_up TEXT, territory TEXT);
CREATE TABLE IF NOT EXISTS quarantine (
    source TEXT, record_id TEXT, reason TEXT);
"""


def init_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def _valid_date(value):
    parts = str(value).split("-")
    if len(parts) != 3:
        return False
    year, month, day = parts
    return year.isdigit() and month.isdigit() and day.isdigit() \
        and 1 <= int(month) <= 12 and 1 <= int(day) <= 31


def ingest(conn, products, hcps, calls):
    """Load feeds; return (loaded_counts, quarantined_counts) per source."""
    loaded = {"products": 0, "hcps": 0, "calls": 0}
    quarantined = {"products": 0, "hcps": 0, "calls": 0}
    for p in products:
        conn.execute("INSERT OR REPLACE INTO stg_products VALUES (?,?,?,?)",
                     (p["product_id"], p["name"], p["therapy"], p["launch_year"]))
        loaded["products"] += 1
    for h in hcps:
        conn.execute("INSERT OR REPLACE INTO stg_hcps VALUES (?,?,?,?,?)",
                     (h["hcp_id"], h["name"], h["specialty"], h["territory"], h["tier"]))
        loaded["hcps"] += 1
    known_hcps = {h["hcp_id"] for h in hcps}
    known_products = {p["product_id"] for p in products}
    for c in calls:
        reason = None
        if c["hcp_id"] not in known_hcps:
            reason = "unknown hcp_id"
        elif c["product_id"] not in known_products:
            reason = "unknown product_id"
        elif not _valid_date(c["call_date"]):
            reason = "bad call_date"
        elif c["duration_min"] < 0 or c["samples_given"] < 0:
            reason = "negative duration or samples"
        if reason:
            conn.execute("INSERT INTO quarantine VALUES (?,?,?)",
                         ("calls", c["call_id"], reason))
            quarantined["calls"] += 1
            continue
        conn.execute("INSERT OR REPLACE INTO stg_calls VALUES (?,?,?,?,?,?,?,?)",
                     (c["call_id"], c["hcp_id"], c["product_id"], c["call_date"],
                      c["duration_min"], c["samples_given"], c["follow_up"], c["territory"]))
        loaded["calls"] += 1
    conn.commit()
    return loaded, quarantined
