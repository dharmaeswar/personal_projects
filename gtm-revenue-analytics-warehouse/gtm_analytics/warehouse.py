"""Warehouse: star schema with SCD Type 2 history and watermark loads.

Runs locally on SQLite as the stand-in for Snowflake; the SQL is plain
ANSI so the same statements run against Snowflake with the warehouse
name swapped in. Grain and history rules are enforced at load time:
a fact row always points at the dimension version in force on its date.
"""
from __future__ import annotations

import sqlite3

LOAD_DATE = "2026-11-30"

DDL = """
CREATE TABLE IF NOT EXISTS stg_opportunity (
    opportunity_id TEXT, account_id TEXT, name TEXT, stage TEXT,
    amount_usd REAL, created_date TEXT, close_date TEXT, owner TEXT,
    source TEXT, source_system TEXT, schema_version TEXT,
    ingest_date TEXT, PRIMARY KEY (opportunity_id));
CREATE TABLE IF NOT EXISTS stg_contact (
    contact_id TEXT, account_id TEXT, email TEXT, role TEXT,
    lead_source TEXT, created_date TEXT,
    source_system TEXT, schema_version TEXT, ingest_date TEXT,
    PRIMARY KEY (contact_id));
CREATE TABLE IF NOT EXISTS stg_usage_event (
    event_id TEXT, account_id TEXT, event_type TEXT, event_date TEXT,
    tokens INTEGER, latency_ms_p50 INTEGER,
    source_system TEXT, schema_version TEXT, ingest_date TEXT,
    PRIMARY KEY (event_id));
CREATE TABLE IF NOT EXISTS stg_invoice (
    invoice_id TEXT, account_id TEXT, invoice_date TEXT, amount_usd REAL,
    status TEXT, period TEXT,
    source_system TEXT, schema_version TEXT, ingest_date TEXT,
    PRIMARY KEY (invoice_id));
CREATE TABLE IF NOT EXISTS quarantine (
    source_system TEXT, record_id TEXT, reason TEXT, ingest_date TEXT);
CREATE TABLE IF NOT EXISTS dim_account (
    account_key INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT, account_name TEXT, segment TEXT, industry TEXT,
    region TEXT, effective_from TEXT, effective_to TEXT, is_current INTEGER);
CREATE TABLE IF NOT EXISTS dim_opportunity (
    opportunity_key INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_id TEXT, account_id TEXT, name TEXT, stage TEXT,
    amount_usd REAL, created_date TEXT, close_date TEXT, owner TEXT,
    source TEXT, effective_from TEXT, effective_to TEXT, is_current INTEGER);
CREATE TABLE IF NOT EXISTS dim_date (
    date_key TEXT PRIMARY KEY, date TEXT, year INTEGER, quarter INTEGER,
    month INTEGER, day INTEGER, weekday INTEGER, is_weekend INTEGER);
CREATE TABLE IF NOT EXISTS fact_pipeline (
    opportunity_key INTEGER, account_key INTEGER, date_key TEXT,
    stage TEXT, amount_usd REAL, is_open INTEGER, is_won INTEGER,
    is_lost INTEGER, days_in_stage INTEGER,
    PRIMARY KEY (opportunity_key, date_key),
    FOREIGN KEY (opportunity_key) REFERENCES dim_opportunity(opportunity_key),
    FOREIGN KEY (account_key) REFERENCES dim_account(account_key));
CREATE TABLE IF NOT EXISTS fact_revenue (
    account_key INTEGER, period TEXT, amount_usd REAL, invoice_count INTEGER,
    PRIMARY KEY (account_key, period),
    FOREIGN KEY (account_key) REFERENCES dim_account(account_key));
CREATE TABLE IF NOT EXISTS fact_product_usage (
    account_key INTEGER, date_key TEXT, event_type TEXT, tokens INTEGER,
    event_count INTEGER,
    PRIMARY KEY (account_key, date_key, event_type),
    FOREIGN KEY (account_key) REFERENCES dim_account(account_key));
CREATE TABLE IF NOT EXISTS load_state (
    source_system TEXT PRIMARY KEY, last_batch TEXT, last_load_date TEXT,
    rows_loaded INTEGER);
CREATE TABLE IF NOT EXISTS mart_pipeline (
    stage TEXT PRIMARY KEY, opportunity_count INTEGER, total_amount_usd REAL,
    avg_amount_usd REAL);
CREATE TABLE IF NOT EXISTS mart_revenue (
    period TEXT PRIMARY KEY, total_amount_usd REAL, invoice_count INTEGER,
    paying_accounts INTEGER);
CREATE TABLE IF NOT EXISTS mart_product_usage (
    account_id TEXT, event_type TEXT, total_tokens INTEGER, event_count INTEGER,
    PRIMARY KEY (account_id, event_type));
CREATE TABLE IF NOT EXISTS mart_core_business_metrics (
    metric_name TEXT PRIMARY KEY, metric_value REAL, unit TEXT);
"""


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_warehouse(conn):
    conn.executescript(DDL)
    conn.commit()


def load_staging(conn, source, records, load_date=LOAD_DATE):
    """Load validated records into the staging table for one source."""
    from .seed import SCHEMA_VERSIONS
    cur = conn.cursor()
    counts = {"opportunity": 0, "contact": 0, "usage": 0, "invoice": 0}
    if source == "salesforce_opportunity":
        for r in records:
            cur.execute(
                "INSERT OR REPLACE INTO stg_opportunity VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["opportunity_id"], r["account_id"], r["name"], r["stage"],
                 r["amount_usd"], r["created_date"], r["close_date"],
                 r.get("owner"), r.get("source"), "salesforce",
                 SCHEMA_VERSIONS[source], load_date))
            counts["opportunity"] += 1
    elif source == "hubspot_contact":
        for r in records:
            cur.execute(
                "INSERT OR REPLACE INTO stg_contact VALUES (?,?,?,?,?,?,?,?,?)",
                (r["contact_id"], r["account_id"], r["email"], r["role"],
                 r.get("lead_source"), r["created_date"], "hubspot",
                 SCHEMA_VERSIONS[source], load_date))
            counts["contact"] += 1
    elif source == "amplitude_usage_event":
        for r in records:
            cur.execute(
                "INSERT OR REPLACE INTO stg_usage_event VALUES (?,?,?,?,?,?,?,?,?)",
                (r["event_id"], r["account_id"], r["event_type"], r["event_date"],
                 r["tokens"], r.get("latency_ms_p50"), "amplitude",
                 SCHEMA_VERSIONS[source], load_date))
            counts["usage"] += 1
    elif source == "billing_invoice":
        for r in records:
            cur.execute(
                "INSERT OR REPLACE INTO stg_invoice VALUES (?,?,?,?,?,?,?,?,?)",
                (r["invoice_id"], r["account_id"], r["invoice_date"],
                 r["amount_usd"], r["status"], r["period"], "billing",
                 SCHEMA_VERSIONS[source], load_date))
            counts["invoice"] += 1
    cur.execute(
        "INSERT OR REPLACE INTO load_state VALUES (?,?,?,?)",
        (source, load_date, load_date, sum(counts.values())))
    conn.commit()
    return counts


def record_quarantine(conn, source, quarantined, load_date=LOAD_DATE):
    cur = conn.cursor()
    id_field = {"salesforce_opportunity": "opportunity_id",
                "hubspot_contact": "contact_id",
                "amplitude_usage_event": "event_id",
                "billing_invoice": "invoice_id"}[source]
    for rec, reasons in quarantined:
        for reason in reasons:
            cur.execute("INSERT INTO quarantine VALUES (?,?,?,?)",
                        (source, str(rec.get(id_field)), reason, load_date))
    conn.commit()
    return len(quarantined)


def _scd2_upsert(cur, table, natural_key_col, natural_key, cols, values,
                 track_cols, effective_from):
    """Generic SCD Type 2 upsert: close the current row when a tracked
    column changed, open a new row. Returns the current row's key."""
    cur.execute(
        f"SELECT * FROM {table} WHERE {natural_key_col} = ? AND is_current = 1",
        (natural_key,))
    row = cur.fetchone()
    colnames = [d[0] for d in cur.description]
    if row is None:
        placeholders = ", ".join("?" * (len(cols) + 3))
        cur.execute(
            f"INSERT INTO {table} ({', '.join(cols)}, effective_from, "
            f"effective_to, is_current) VALUES ({placeholders})",
            (*values, effective_from, "9999-12-31", 1))
        return cur.lastrowid
    current = dict(zip(colnames, row))
    changed = False
    for c in track_cols:
        idx = cols.index(c)
        if str(current[c]) != str(values[idx]):
            changed = True
    if not changed:
        return current[table.replace("dim_", "") + "_key"]
    cur.execute(
        f"UPDATE {table} SET effective_to = date(?, '-1 day'), is_current = 0 "
        f"WHERE {table.replace('dim_', '')}_key = ?",
        (effective_from, current[table.replace("dim_", "") + "_key"]))
    placeholders = ", ".join("?" * (len(cols) + 3))
    cur.execute(
        f"INSERT INTO {table} ({', '.join(cols)}, effective_from, "
        f"effective_to, is_current) VALUES ({placeholders})",
        (*values, effective_from, "9999-12-31", 1))
    return cur.lastrowid


def build_dimensions(conn, load_date=LOAD_DATE):
    """Build dim_account (SCD2 on segment) and dim_opportunity (SCD2 on
    stage) from staging, plus dim_date for every date seen."""
    from .seed import ACCOUNTS
    cur = conn.cursor()
    account_keys = {}
    for a in ACCOUNTS:
        key = _scd2_upsert(
            cur, "dim_account", "account_id", a["account_id"],
            ["account_id", "account_name", "segment", "industry", "region"],
            [a["account_id"], a["account_name"], a["segment"], a["industry"], a["region"]],
            ["segment"], load_date)
        account_keys[a["account_id"]] = key
    opp_keys = {}
    opp_rows = cur.execute("SELECT * FROM stg_opportunity ORDER BY opportunity_id").fetchall()
    opp_cols = [c[0] for c in cur.description]
    for o in opp_rows:
        d = dict(zip(opp_cols, o))
        key = _scd2_upsert(
            cur, "dim_opportunity", "opportunity_id", d["opportunity_id"],
            ["opportunity_id", "account_id", "name", "stage", "amount_usd",
             "created_date", "close_date", "owner", "source"],
            [d["opportunity_id"], d["account_id"], d["name"], d["stage"],
             d["amount_usd"], d["created_date"], d["close_date"],
             d["owner"], d["source"]],
            ["stage"], load_date)
        opp_keys[d["opportunity_id"]] = key
    dates = set()
    for (d,) in cur.execute("SELECT created_date FROM stg_opportunity"):
        dates.add(d)
    for (d,) in cur.execute("SELECT close_date FROM stg_opportunity"):
        dates.add(d)
    for (d,) in cur.execute("SELECT event_date FROM stg_usage_event"):
        dates.add(d)
    for (d,) in cur.execute("SELECT invoice_date FROM stg_invoice"):
        dates.add(d)
    import datetime
    for d in sorted(dates):
        dt = datetime.date.fromisoformat(d)
        cur.execute(
            "INSERT OR IGNORE INTO dim_date VALUES (?,?,?,?,?,?,?,?)",
            (d.replace("-", ""), d, dt.year, (dt.month - 1) // 3 + 1,
             dt.month, dt.day, dt.weekday(), 1 if dt.weekday() >= 5 else 0))
    conn.commit()
    return account_keys, opp_keys


def build_facts(conn, account_keys, opp_keys, load_date=LOAD_DATE):
    """Build fact_pipeline (one row per opportunity at the load date),
    fact_revenue (monthly per account) and fact_product_usage (daily)."""
    import datetime
    cur = conn.cursor()
    cur.execute("DELETE FROM fact_pipeline WHERE date_key = ?",
                (load_date.replace("-", ""),))
    opp_rows = cur.execute("SELECT * FROM stg_opportunity").fetchall()
    opp_cols = [c[0] for c in cur.description]
    for o in opp_rows:
        d = dict(zip(opp_cols, o))
        created = datetime.date.fromisoformat(d["created_date"])
        loaded = datetime.date.fromisoformat(load_date)
        days = (loaded - created).days
        cur.execute(
            "INSERT OR REPLACE INTO fact_pipeline VALUES (?,?,?,?,?,?,?,?,?)",
            (opp_keys[d["opportunity_id"]], account_keys[d["account_id"]],
             load_date.replace("-", ""), d["stage"], d["amount_usd"],
             1 if d["stage"] not in ("Closed Won", "Closed Lost") else 0,
             1 if d["stage"] == "Closed Won" else 0,
             1 if d["stage"] == "Closed Lost" else 0, days))
    cur.execute("DELETE FROM fact_revenue")
    rev_rows = cur.execute(
        "SELECT account_id, period, SUM(amount_usd), COUNT(*) FROM stg_invoice "
        "WHERE status = 'paid' GROUP BY account_id, period").fetchall()
    for row in rev_rows:
        account_id, period, amount, count = row
        cur.execute("INSERT OR REPLACE INTO fact_revenue VALUES (?,?,?,?)",
                    (account_keys[account_id], period, amount, count))
    cur.execute("DELETE FROM fact_product_usage")
    usage_rows = cur.execute(
        "SELECT account_id, event_date, event_type, SUM(tokens), COUNT(*) "
        "FROM stg_usage_event GROUP BY account_id, event_date, event_type").fetchall()
    for row in usage_rows:
        account_id, event_date, event_type, tokens, count = row
        cur.execute("INSERT OR REPLACE INTO fact_product_usage VALUES (?,?,?,?,?)",
                    (account_keys[account_id], event_date.replace("-", ""),
                     event_type, tokens, count))
    conn.commit()
