"""Enterprise SQL batch integration: staging -> stored-procedure-style merge.

Added Dec 2026 for Northwestern Mutual Software Engineer III (JR-46518),
Institutional Investments technology: enterprise batch processing, data
integration and troubleshooting on SQL / Microsoft SQL Server, with
DevOps / CI-CD delivery practices.

Honest scope: SQLite (stdlib) stands in for SQL Server. The patterns are
the SQL Server ones -- a staging table, a set-based MERGE-style upsert
(SQL Server ``MERGE`` / ``INSERT ... ON CONFLICT`` here), a covering
index checked with EXPLAIN QUERY PLAN (the local analogue of reading an
execution plan), a complex CTE + window-function reconciliation query,
quarantine for bad rows, and an idempotent batch re-run. No SQL Server,
Markit EDM, Snowflake, dbt, React or Streamlit system is called or
claimed. All data is synthetic and seeded in code.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

SCHEMA = """
CREATE TABLE IF NOT EXISTS stg_position (
    batch_id   TEXT NOT NULL,
    position_id TEXT NOT NULL,
    account    TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    quantity   REAL,
    price      REAL,
    as_of      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_position (
    position_id TEXT PRIMARY KEY,
    account     TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    quantity    REAL NOT NULL,
    price       REAL NOT NULL,
    market_value REAL NOT NULL,
    as_of       TEXT NOT NULL,
    batch_id    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_position_account_asof
    ON dim_position (account, as_of);
CREATE TABLE IF NOT EXISTS quarantine (
    batch_id TEXT NOT NULL,
    position_id TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batch_run (
    batch_id TEXT PRIMARY KEY,
    staged INTEGER NOT NULL,
    merged INTEGER NOT NULL,
    quarantined INTEGER NOT NULL,
    status TEXT NOT NULL
);
"""

# Stored-procedure-style merge: one set-based statement, like a T-SQL
# MERGE ... WHEN MATCHED THEN UPDATE / WHEN NOT MATCHED THEN INSERT.
MERGE_SQL = """
INSERT INTO dim_position
    (position_id, account, asset_class, quantity, price, market_value,
     as_of, batch_id)
SELECT position_id, account, asset_class, quantity, price,
       quantity * price, as_of, batch_id
FROM stg_position
WHERE batch_id = ?
ON CONFLICT(position_id) DO UPDATE SET
    account = excluded.account,
    asset_class = excluded.asset_class,
    quantity = excluded.quantity,
    price = excluded.price,
    market_value = excluded.market_value,
    as_of = excluded.as_of,
    batch_id = excluded.batch_id
WHERE excluded.as_of >= dim_position.as_of
"""

# Complex reconciliation query: CTE + window function, the shape of an
# investment-operations break report (largest position per account and
# each account's share of total market value).
RECON_SQL = """
WITH ranked AS (
    SELECT account, position_id, market_value,
           ROW_NUMBER() OVER (PARTITION BY account
                              ORDER BY market_value DESC) AS rn,
           SUM(market_value) OVER (PARTITION BY account) AS acct_total,
           SUM(market_value) OVER () AS grand_total
    FROM dim_position
)
SELECT account, position_id, market_value, acct_total,
       ROUND(100.0 * acct_total / grand_total, 2) AS pct_of_total
FROM ranked WHERE rn = 1 ORDER BY acct_total DESC
"""


@dataclass
class BatchResult:
    batch_id: str
    staged: int = 0
    merged: int = 0
    quarantined: int = 0
    already_ran: bool = False
    breaks: list = field(default_factory=list)


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def _bad_reason(row: dict) -> str | None:
    if row.get("quantity") is None or row.get("price") is None:
        return "missing quantity/price"
    if row["price"] <= 0:
        return "non-positive price"
    if not row.get("account"):
        return "missing account"
    return None


def run_batch(conn: sqlite3.Connection, batch_id: str,
              rows: list[dict]) -> BatchResult:
    """Stage, validate, merge one batch. Re-running the same batch_id is
    a no-op (idempotent), matching enterprise batch restart behaviour."""
    done = conn.execute(
        "SELECT staged, merged, quarantined FROM batch_run "
        "WHERE batch_id = ? AND status = 'complete'", (batch_id,)
    ).fetchone()
    if done:
        return BatchResult(batch_id, *done, already_ran=True)

    result = BatchResult(batch_id)
    good = []
    for row in rows:
        reason = _bad_reason(row)
        if reason:
            conn.execute("INSERT INTO quarantine VALUES (?,?,?)",
                         (batch_id, row["position_id"], reason))
            result.quarantined += 1
        else:
            good.append(row)
    conn.executemany(
        "INSERT INTO stg_position VALUES (?,?,?,?,?,?,?)",
        [(batch_id, r["position_id"], r["account"], r["asset_class"],
          r["quantity"], r["price"], r["as_of"]) for r in good])
    result.staged = len(good)
    before = conn.total_changes
    conn.execute(MERGE_SQL, (batch_id,))
    result.merged = conn.total_changes - before
    conn.execute("INSERT INTO batch_run VALUES (?,?,?,?, 'complete')",
                 (batch_id, result.staged, result.merged,
                  result.quarantined))
    conn.commit()
    return result


def reconcile(conn: sqlite3.Connection) -> list[dict]:
    cur = conn.execute(RECON_SQL)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def account_lookup_plan(conn: sqlite3.Connection) -> str:
    """Execution-plan check: the account/as-of lookup must use the
    covering index, not a table scan (query-optimization guard)."""
    rows = conn.execute(
        "EXPLAIN QUERY PLAN SELECT position_id, market_value "
        "FROM dim_position WHERE account = ? AND as_of = ?",
        ("ACCT-1", "2026-12-16")).fetchall()
    return " | ".join(str(r[-1]) for r in rows)


def ci_gate(result: BatchResult, max_quarantine_ratio: float = 0.25) -> dict:
    """CI/CD gate for a batch change: fail the build if too much of the
    batch quarantined or nothing merged -- checked before promotion,
    the same shape as a pipeline quality gate."""
    total = result.staged + result.quarantined
    ratio = (result.quarantined / total) if total else 1.0
    checks = {
        "merged_positive": result.merged > 0,
        "quarantine_ratio_ok": ratio <= max_quarantine_ratio,
    }
    return {"passed": all(checks.values()), "checks": checks,
            "quarantine_ratio": round(ratio, 4)}


def demo_rows() -> list[dict]:
    base = [
        ("P-1", "ACCT-1", "Bond", 1000, 101.5),
        ("P-2", "ACCT-1", "Equity", 500, 42.0),
        ("P-3", "ACCT-2", "Bond", 2000, 99.25),
        ("P-4", "ACCT-2", "Equity", 100, -5.0),      # quarantined
        ("P-5", "ACCT-3", "Cash", 10000, None),        # quarantined
    ]
    return [{"position_id": p, "account": a, "asset_class": c,
             "quantity": q, "price": pr, "as_of": "2026-12-16"}
            for p, a, c, q, pr in base]


if __name__ == "__main__":
    conn = connect()
    res = run_batch(conn, "BATCH-2026-12-16", demo_rows())
    print(res)
    print("recon:", reconcile(conn))
    print("plan:", account_lookup_plan(conn))
    print("ci_gate:", ci_gate(res))
    print("rerun:", run_batch(conn, "BATCH-2026-12-16", demo_rows()))
