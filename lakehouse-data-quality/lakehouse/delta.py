"""Delta Lake patterns on the lakehouse orders tables: MERGE upserts,
Change Data Feed, time travel, schema evolution, SCD Type 2, table
optimization, an operational-store sync, Auto Loader-style incremental
ingest, and a feature pipeline for ML workloads.

This runs locally with pandas + Parquet — no Databricks runtime, Delta
Lake engine, Lakebase service, Unity Catalog, or PostgreSQL server is
involved. Each function names the Databricks / Delta Lake operation it
mirrors, so the same logic maps one-to-one onto a real Databricks job:

- ``DeltaTable.merge`` -> ``MERGE INTO ... WHEN MATCHED THEN UPDATE /
  WHEN NOT MATCHED THEN INSERT`` (Delta Lake MERGE).
- Change Data Feed -> Delta Lake CDF: every MERGE writes change rows
  (``insert``, ``update_preimage`` / ``update_postimage``, ``delete``)
  tagged with the commit version, readable with ``read_change_feed``.
- ``DeltaTable.read(version=...)`` -> Delta time travel
  (``VERSION AS OF`` / ``TIMESTAMP AS OF``); every commit keeps an
  immutable version snapshot.
- ``evolve_schema`` -> Delta schema evolution (``mergeSchema``): a new
  nullable column is added without rewriting history.
- ``optimize`` -> ``OPTIMIZE`` (compaction, Z-ordered on the key).
- ``vacuum`` -> ``VACUUM`` (drops version snapshots older than the
  retention window; the log is kept).
- ``scd2_apply`` -> a Type 2 slowly changing dimension load.
- ``OperationalStore`` -> the low-latency operational store (Lakebase /
  managed PostgreSQL in the JD): SQLite stands in for PostgreSQL here,
  with an upsert sync and an indexed key for point lookups.
- ``load_new_files`` -> Auto Loader incremental ingest: a checkpoint
  records which landing files were already processed.
- ``build_features`` -> a feature pipeline for ML workloads
  (per-customer aggregates an MLflow-style run log records).

All data is synthetic and seeded (seed 42), from ``lakehouse.data``.
Nothing here claims a production Delta Lake run.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

LOG_FILE = "_delta_log.json"
VERSIONS_DIR = "versions"
CDF_DIR = "cdf"

CDF_COLUMNS = ["order_id", "change_type", "commit_version", "commit_timestamp"]


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class DeltaTable:
    """A versioned table with Delta Lake semantics, stored as Parquet."""

    def __init__(self, table_dir: str | Path, key: str):
        self.dir = Path(table_dir)
        self.key = key
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / VERSIONS_DIR).mkdir(exist_ok=True)
        (self.dir / CDF_DIR).mkdir(exist_ok=True)

    # -- log ---------------------------------------------------------
    def _log_path(self) -> Path:
        return self.dir / LOG_FILE

    def log(self) -> list[dict]:
        if not self._log_path().exists():
            return []
        return json.loads(self._log_path().read_text())

    def _append_log(self, operation: str, rows_added: int, rows_removed: int,
                    schema_version: int | None = None) -> dict:
        entries = self.log()
        entry = {
            "version": len(entries) + 1,
            "operation": operation,
            "rows_added": rows_added,
            "rows_removed": rows_removed,
            "schema_version": schema_version if schema_version is not None
            else (entries[-1]["schema_version"] if entries else 1),
            "timestamp": _utcnow(),
        }
        entries.append(entry)
        self._log_path().write_text(json.dumps(entries, indent=2))
        return entry

    # -- state -------------------------------------------------------
    def _data_path(self) -> Path:
        return self.dir / "data.parquet"

    def _snapshot_path(self, version: int) -> Path:
        return self.dir / VERSIONS_DIR / f"v{version:04d}.parquet"

    def _save_version(self, df: pd.DataFrame, entry: dict) -> None:
        df.to_parquet(self._data_path(), index=False)
        df.to_parquet(self._snapshot_path(entry["version"]), index=False)

    def read(self, version: int | None = None) -> pd.DataFrame:
        """Current state, or the state as of ``version`` (time travel)."""
        if version is None:
            return pd.read_parquet(self._data_path())
        path = self._snapshot_path(version)
        if not path.exists():
            raise ValueError(f"no snapshot for version {version} "
                             f"(it may have been vacuumed)")
        return pd.read_parquet(path)

    def current_version(self) -> int:
        entries = self.log()
        return entries[-1]["version"] if entries else 0

    def schema_version(self) -> int:
        entries = self.log()
        return entries[-1]["schema_version"] if entries else 1

    # -- writes ------------------------------------------------------
    def create(self, df: pd.DataFrame) -> dict:
        """Initial load (version 1). The key must be unique."""
        if df[self.key].duplicated().any():
            raise ValueError(f"duplicate {self.key} in initial load")
        entry = self._append_log("CREATE", rows_added=len(df), rows_removed=0)
        self._save_version(df.reset_index(drop=True), entry)
        self._write_cdf(df, "insert", entry["version"])
        return entry

    def _write_cdf(self, changes: pd.DataFrame, change_type: str,
                   version: int) -> None:
        """Append one CDF file per change type for a commit version."""
        if changes.empty:
            return
        cdf = changes.copy()
        cdf["change_type"] = change_type
        cdf["commit_version"] = version
        cdf["commit_timestamp"] = _utcnow()
        path = self.dir / CDF_DIR / f"v{version:04d}_{change_type}.parquet"
        cdf.to_parquet(path, index=False)

    def merge(self, source: pd.DataFrame, merge_schema: bool = False,
              new_columns: dict[str, object] | None = None) -> dict:
        """Delta MERGE: matched keys UPDATE, unmatched keys INSERT.

        ``merge_schema`` allows ``source`` to carry columns the table does
        not have yet; they are added first (schema evolution) with
        ``new_columns`` giving the default value for existing rows.
        Returns counts of inserted / updated rows and the new version.
        """
        current = self.read()
        if source[self.key].duplicated().any():
            raise ValueError(f"duplicate {self.key} in merge source")
        new_cols = [c for c in source.columns if c not in current.columns]
        if new_cols and not merge_schema:
            raise ValueError(
                f"source has new columns {new_cols}; pass merge_schema=True")
        for col in new_cols:
            default = (new_columns or {}).get(col)
            current[col] = default
        # Align column order: table columns first, then any new ones.
        cols = list(current.columns)
        for col in source.columns:
            if col not in cols:
                cols.append(col)
        source = source.reindex(columns=cols)
        current = current.reindex(columns=cols)

        matched = source[self.key].isin(set(current[self.key]))
        to_update = source[matched].reset_index(drop=True)
        to_insert = source[~matched].reset_index(drop=True)
        preimage = current[current[self.key].isin(set(to_update[self.key]))]

        updated = current.set_index(self.key)
        for _, row in to_update.iterrows():
            updated.loc[row[self.key]] = row.drop(labels=[self.key])
        merged = pd.concat(
            [updated.reset_index(), to_insert], ignore_index=True
        ).sort_values(self.key).reset_index(drop=True)

        entry = self._append_log(
            "MERGE", rows_added=len(to_insert), rows_removed=0,
            schema_version=self.schema_version() + (1 if new_cols else 0))
        self._save_version(merged, entry)
        self._write_cdf(preimage, "update_preimage", entry["version"])
        self._write_cdf(to_update, "update_postimage", entry["version"])
        self._write_cdf(to_insert, "insert", entry["version"])
        return {"version": entry["version"], "inserted": len(to_insert),
                "updated": len(to_update), "rows": len(merged)}

    def delete(self, keys: list) -> dict:
        """Delete rows by key (``DELETE FROM ... WHERE key IN ...``)."""
        current = self.read()
        doomed = current[current[self.key].isin(set(keys))]
        kept = current[~current[self.key].isin(set(keys))].reset_index(drop=True)
        entry = self._append_log("DELETE", rows_added=0,
                                 rows_removed=len(doomed))
        self._save_version(kept, entry)
        self._write_cdf(doomed, "delete", entry["version"])
        return {"version": entry["version"], "deleted": len(doomed),
                "rows": len(kept)}

    def evolve_schema(self, column: str, default: object = None) -> dict:
        """Add a nullable column (Delta ``mergeSchema`` / ``ADD COLUMN``)."""
        current = self.read()
        if column in current.columns:
            raise ValueError(f"column {column} already exists")
        current[column] = default
        entry = self._append_log(
            "SCHEMA_EVOLUTION", rows_added=0, rows_removed=0,
            schema_version=self.schema_version() + 1)
        self._save_version(current, entry)
        return {"version": entry["version"],
                "schema_version": entry["schema_version"],
                "columns": list(current.columns)}

    def optimize(self) -> dict:
        """Compaction: rewrite sorted (Z-ordered) on the key (``OPTIMIZE``)."""
        current = self.read().sort_values(self.key).reset_index(drop=True)
        entry = self._append_log("OPTIMIZE", rows_added=len(current),
                                 rows_removed=len(current))
        self._save_version(current, entry)
        return {"version": entry["version"], "rows": len(current)}

    def vacuum(self, retain_versions: int = 2) -> dict:
        """Drop version snapshots older than the retention window (``VACUUM``)."""
        entries = self.log()
        keep_from = max(1, len(entries) - retain_versions + 1)
        removed = 0
        for path in (self.dir / VERSIONS_DIR).glob("v*.parquet"):
            version = int(path.stem[1:])
            if version < keep_from:
                path.unlink()
                removed += 1
        return {"retained_from_version": keep_from,
                "snapshots_removed": removed}

    def read_change_feed(self, start_version: int,
                         end_version: int | None = None) -> pd.DataFrame:
        """Read the Change Data Feed for a version range (inclusive)."""
        end = end_version if end_version is not None else self.current_version()
        frames = []
        for path in sorted((self.dir / CDF_DIR).glob("v*.parquet")):
            version = int(path.stem.split("_")[0][1:])
            if start_version <= version <= end:
                frames.append(pd.read_parquet(path))
        if not frames:
            return pd.DataFrame(columns=CDF_COLUMNS)
        return pd.concat(frames, ignore_index=True).sort_values(
            ["commit_version", "change_type", self.key]).reset_index(drop=True)


def scd2_apply(dim: pd.DataFrame, source: pd.DataFrame, key: str,
               tracked: list[str], effective_date: str) -> tuple[pd.DataFrame, dict]:
    """Apply a Type 2 slowly changing dimension load.

    ``dim`` carries ``dim_sk`` (surrogate key), ``valid_from``,
    ``valid_to`` and ``is_current``. A source row whose tracked columns
    changed closes the current row (``valid_to``, ``is_current=False``)
    and opens a new current row; a new key inserts a current row;
    an unchanged row is a no-op. Returns (new dim, counts).
    """
    dim = dim.copy()
    stats = {"inserted": 0, "updated": 0, "unchanged": 0}
    next_sk = int(dim["dim_sk"].max()) + 1 if len(dim) else 1
    new_rows = []
    for _, src in source.iterrows():
        current = dim[(dim[key] == src[key]) & (dim["is_current"])]
        if current.empty:
            row = {c: src[c] for c in tracked}
            row.update({key: src[key], "dim_sk": next_sk,
                        "valid_from": effective_date, "valid_to": None,
                        "is_current": True})
            new_rows.append(row)
            next_sk += 1
            stats["inserted"] += 1
            continue
        cur = current.iloc[0]
        changed = any(str(cur[c]) != str(src[c]) for c in tracked)
        if not changed:
            stats["unchanged"] += 1
            continue
        dim.loc[current.index, "valid_to"] = effective_date
        dim.loc[current.index, "is_current"] = False
        row = {c: src[c] for c in tracked}
        row.update({key: src[key], "dim_sk": next_sk,
                    "valid_from": effective_date, "valid_to": None,
                    "is_current": True})
        new_rows.append(row)
        next_sk += 1
        stats["updated"] += 1
    if new_rows:
        dim = pd.concat([dim, pd.DataFrame(new_rows)], ignore_index=True)
    return dim.sort_values("dim_sk").reset_index(drop=True), stats


class OperationalStore:
    """Low-latency operational store (Lakebase / managed PostgreSQL).

    SQLite stands in for PostgreSQL here: same relational model —
    a table with a primary key, an upsert sync from the lakehouse, and
    an index for point lookups — with no PostgreSQL server involved.
    """

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")

    def sync(self, df: pd.DataFrame, table: str, key: str,
             index_columns: list[str] | None = None) -> dict:
        """Upsert the current lakehouse rows into the operational table."""
        cols = list(df.columns)
        col_defs = ", ".join(f'"{c}" TEXT' for c in cols)
        self.conn.execute(
            f'CREATE TABLE IF NOT EXISTS "{table}" ({col_defs}, '
            f'PRIMARY KEY ("{key}"))')
        placeholders = ", ".join("?" * len(cols))
        updates = ", ".join(f'"{c}"=excluded."{c}"' for c in cols if c != key)
        sql = (f'INSERT INTO "{table}" VALUES ({placeholders}) '
               f'ON CONFLICT("{key}") DO UPDATE SET {updates}')
        rows = [[("" if pd.isna(v) else str(v)) for v in row]
                for row in df[cols].itertuples(index=False)]
        self.conn.executemany(sql, rows)
        for col in index_columns or []:
            self.conn.execute(
                f'CREATE INDEX IF NOT EXISTS "idx_{table}_{col}" '
                f'ON "{table}" ("{col}")')
        self.conn.commit()
        return {"table": table, "rows_upserted": len(rows)}

    def lookup(self, table: str, key: str, value: str) -> dict | None:
        cur = self.conn.execute(
            f'SELECT * FROM "{table}" WHERE "{key}" = ?', (value,))
        row = cur.fetchone()
        if row is None:
            return None
        return dict(zip([d[0] for d in cur.description], row))

    def count(self, table: str) -> int:
        return self.conn.execute(
            f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]

    def close(self) -> None:
        self.conn.close()


def load_new_files(landing_dir: str | Path, checkpoint_path: str | Path,
                   pattern: str = "*.parquet") -> tuple[pd.DataFrame, dict]:
    """Auto Loader-style incremental ingest: read only landing files the
    checkpoint has not seen yet, then record them as processed."""
    landing = Path(landing_dir)
    checkpoint_file = Path(checkpoint_path)
    processed: list[str] = []
    if checkpoint_file.exists():
        processed = json.loads(checkpoint_file.read_text()).get("processed", [])
    new_files = sorted(p for p in landing.glob(pattern)
                       if p.name not in processed)
    frames = [pd.read_parquet(p) for p in new_files]
    checkpoint_file.parent.mkdir(parents=True, exist_ok=True)
    checkpoint_file.write_text(json.dumps(
        {"processed": processed + [p.name for p in new_files]}, indent=2))
    combined = pd.concat(frames, ignore_index=True) if frames \
        else pd.DataFrame()
    return combined, {"files_read": len(new_files),
                      "rows": len(combined),
                      "files": [p.name for p in new_files]}


def build_features(silver_orders: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """Per-customer feature table for ML workloads (feature engineering):
    order count, total spend, average order value, distinct products,
    days since the last order as of ``as_of``."""
    orders = silver_orders.copy()
    orders["order_date"] = pd.to_datetime(orders["order_date"])
    as_of_ts = pd.Timestamp(as_of)
    features = (
        orders.groupby("customer_id", as_index=False)
        .agg(order_count=("order_id", "count"),
             total_spend=("total_amount", "sum"),
             distinct_products=("product_id", "nunique"),
             last_order_date=("order_date", "max"))
    )
    features["avg_order_value"] = (
        features["total_spend"] / features["order_count"]).round(2)
    features["days_since_last_order"] = (
        as_of_ts - features["last_order_date"]).dt.days
    features["total_spend"] = features["total_spend"].round(2)
    features["as_of"] = as_of
    return features.sort_values("customer_id").reset_index(drop=True)


def record_run(out_path: str | Path, run_name: str, params: dict,
               metrics: dict) -> dict:
    """Write an MLflow-style run record (a JSON log, not an MLflow run)."""
    record = {"run_name": run_name, "params": params, "metrics": metrics,
              "timestamp": _utcnow()}
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2))
    return record
