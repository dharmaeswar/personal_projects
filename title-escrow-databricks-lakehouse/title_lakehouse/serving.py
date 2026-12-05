"""Lakebase-style operational store + Unity Catalog-style governance.

Lakebase is Databricks' managed PostgreSQL: curated data synced from the
lakehouse serves applications, APIs and AI agents at low latency, with
branching and point-in-time restore. Here the operational store is SQLite
(the same relational shape: indexed table, transactions, point-in-time
restore from a silver snapshot version) — the runtime is local, the
pattern is the same.

Governance mirrors Unity Catalog: column masks for PII (borrower name,
SSN last-4) and a lineage log recording every write (source -> target,
row counts, run id).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

import pandas as pd


def mask_name(name: str) -> str:
    parts = str(name).split()
    if not parts:
        return "***"
    return f"{parts[0][0]}*** {parts[-1][0]}***" if len(parts) > 1 else f"{parts[0][0]}***"


def mask_ssn_last4(last4: str) -> str:
    return "hash:" + hashlib.sha256(str(last4).encode()).hexdigest()[:12]


def apply_masks(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if "borrower_name" in out.columns:
        out["borrower_name"] = out["borrower_name"].map(mask_name)
    if "borrower_ssn_last4" in out.columns:
        out["borrower_ssn_last4"] = out["borrower_ssn_last4"].map(mask_ssn_last4)
    return out


class Lineage:
    """Append-only lineage log (Unity Catalog lineage equivalent)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("")

    def record(self, run_id: str, source: str, target: str, rows: int) -> None:
        entry = {"run_id": run_id, "source": source, "target": target,
                 "rows": rows}
        with open(self.path, "a") as f:
            f.write(json.dumps(entry) + "\n")

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]


def sync_operational_store(current_orders: pd.DataFrame, db_path: Path) -> dict:
    """Sync the current title-order dimension into the operational store."""
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()
    masked = apply_masks(current_orders)
    conn = sqlite3.connect(db_path)
    masked.to_sql("title_order_current", conn, index=False)
    conn.execute("CREATE INDEX idx_order ON title_order_current(order_id)")
    conn.execute("CREATE INDEX idx_parcel ON title_order_current(parcel_id)")
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM title_order_current").fetchone()[0]
    conn.close()
    return {"rows_synced": int(n), "db": str(db_path)}


def lookup(db_path: Path, order_id: str) -> tuple[dict | None, float]:
    """Point lookup by order_id, timed (low-latency operational read)."""
    t0 = time.perf_counter()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM title_order_current WHERE order_id = ?",
                       (order_id,)).fetchone()
    conn.close()
    return (dict(row) if row else None, time.perf_counter() - t0)


def restore_as_of(silver_orders_version: pd.DataFrame, db_path: Path) -> dict:
    """Point-in-time restore: rebuild the store from a silver snapshot."""
    return sync_operational_store(silver_orders_version, db_path)
