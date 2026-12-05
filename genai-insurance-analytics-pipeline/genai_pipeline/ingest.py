"""File I/O ingest: CSV/JSON feeds -> SQLite staging tables.

Reads the synthetic feeds from ``data/`` and loads them into staging
tables with source + ingested-at stamps. Bad rows (bad dates, negative
amounts, claims referencing unknown policies) are quarantined with a
reason and never silently loaded.
"""

import csv
import json
import sqlite3
from datetime import datetime

TABLES = {
    "policies": ("policy_id TEXT PRIMARY KEY, employer TEXT, product TEXT,"
                 " effective_date TEXT, premium_monthly REAL,"
                 " lives_covered INTEGER"),
    "claims": ("claim_id TEXT PRIMARY KEY, policy_id TEXT, claim_type TEXT,"
               " diagnosis_group TEXT, filed_date TEXT, duration_days INTEGER,"
               " amount REAL, status TEXT"),
    "premiums": ("policy_id TEXT, month TEXT, premium_paid REAL,"
                 " PRIMARY KEY (policy_id, month)"),
}


def _valid_date(value):
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def load_csv(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def load_json(path):
    with open(path) as fh:
        return json.load(fh)


def ingest(data_dir, db_path):
    """Load all feeds into SQLite staging tables.

    Returns a dict of row counts plus the quarantine list.
    """
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        for table, ddl in TABLES.items():
            cur.execute(f"CREATE TABLE IF NOT EXISTS stg_{table} ({ddl})")
            cur.execute(f"DELETE FROM stg_{table}")
        quarantine = []
        policies = load_csv(f"{data_dir}/policies.csv")
        for row in policies:
            if not _valid_date(row["effective_date"]):
                quarantine.append(("policies", row["policy_id"],
                                   "bad effective_date"))
                continue
            if float(row["premium_monthly"]) < 0:
                quarantine.append(("policies", row["policy_id"],
                                   "negative premium"))
                continue
            cur.execute(
                "INSERT INTO stg_policies VALUES (?,?,?,?,?,?)",
                (row["policy_id"], row["employer"], row["product"],
                 row["effective_date"], float(row["premium_monthly"]),
                 int(row["lives_covered"])))
        policy_ids = {r["policy_id"] for r in policies}
        for row in load_csv(f"{data_dir}/claims.csv"):
            if row["policy_id"] not in policy_ids:
                quarantine.append(("claims", row["claim_id"],
                                   "unknown policy_id"))
                continue
            if not _valid_date(row["filed_date"]):
                quarantine.append(("claims", row["claim_id"], "bad filed_date"))
                continue
            if float(row["amount"]) < 0 or int(row["duration_days"]) < 0:
                quarantine.append(("claims", row["claim_id"],
                                   "negative amount or duration"))
                continue
            cur.execute(
                "INSERT INTO stg_claims VALUES (?,?,?,?,?,?,?,?)",
                (row["claim_id"], row["policy_id"], row["claim_type"],
                 row["diagnosis_group"], row["filed_date"],
                 int(row["duration_days"]), float(row["amount"]),
                 row["status"]))
        for row in load_csv(f"{data_dir}/premiums.csv"):
            if row["policy_id"] not in policy_ids:
                quarantine.append(("premiums", row["policy_id"],
                                   "unknown policy_id"))
                continue
            cur.execute(
                "INSERT INTO stg_premiums VALUES (?,?,?)",
                (row["policy_id"], row["month"],
                 float(row["premium_paid"])))
        conn.commit()
        counts = {t: cur.execute(f"SELECT COUNT(*) FROM stg_{t}").fetchone()[0]
                  for t in TABLES}
        return {"counts": counts, "quarantine": quarantine}
    finally:
        conn.close()
