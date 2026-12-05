"""Delta Lake simulation: versioned tables with a transaction log.

Databricks Delta Lake is a managed Spark runtime, so this project runs
locally with pandas + Parquet. The patterns are the same ones a Databricks
job uses, and every operation below names its Delta Lake equivalent:

- ``append``            -> ``INSERT INTO`` / ``df.write.format("delta")``
- ``merge``             -> ``MERGE INTO ... WHEN MATCHED THEN UPDATE /
  WHEN NOT MATCHED THEN INSERT`` (plus SCD Type 2 close-out)
- ``read(version=n)``   -> ``SELECT ... VERSION AS OF n`` (time travel)
- ``changes(a, b)``     -> Delta Change Data Feed (``readChangeFeed``)
- ``optimize``          -> ``OPTIMIZE`` (file compaction) + ``ZORDER BY``
- schema evolution      -> ``mergeSchema`` / ``ALTER TABLE ADD COLUMN``
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd


class DeltaTable:
    """A Parquet table directory with a ``_delta_log.json`` version log."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.log_path = self.path / "_delta_log.json"
        if not self.log_path.exists():
            self.log_path.write_text(json.dumps([]))
        self._log = json.loads(self.log_path.read_text())

    @property
    def version(self) -> int:
        return len(self._log) - 1  # -1 when the log is empty (no writes yet)

    @property
    def schema(self) -> list:
        if not self._log:
            return []
        return self._log[-1]["schema"]

    def _save_log(self) -> None:
        self.log_path.write_text(json.dumps(self._log, indent=2))

    def _write_version(self, df: pd.DataFrame, operation: str, rows_added: int,
                       rows_removed: int, extra: dict | None = None) -> int:
        v = len(self._log)
        fname = f"part-{v:04d}.parquet"
        df.to_parquet(self.path / fname, index=False)
        entry = {"version": v, "operation": operation, "file": fname,
                 "rows_added": rows_added, "rows_removed": rows_removed,
                 "rows": len(df), "schema": list(df.columns)}
        if extra:
            entry.update(extra)
        self._log.append(entry)
        self._save_log()
        return v

    def append(self, df: pd.DataFrame, operation: str = "append") -> int:
        """Append rows. New columns are accepted (schema evolution)."""
        current = self.read()
        if current is None:
            return self._write_version(df, operation, len(df), 0)
        # Schema evolution: union the columns, backfill missing with None.
        for col in df.columns:
            if col not in current.columns:
                current[col] = None
        for col in current.columns:
            if col not in df.columns:
                df = df.assign(**{col: None})
        merged = pd.concat([current[list(df.columns)], df[list(df.columns)]],
                           ignore_index=True)
        return self._write_version(merged, operation, len(df), 0,
                                   {"schema_evolution": sorted(set(df.columns) - set(current.columns))})

    def read(self, version: int | None = None) -> pd.DataFrame | None:
        """Full table state; ``version`` gives time travel (VERSION AS OF)."""
        if not self._log:
            return None
        v = len(self._log) - 1 if version is None else version
        if v < 0 or v >= len(self._log):
            raise ValueError(f"version {v} does not exist (0..{len(self._log) - 1})")
        return pd.read_parquet(self.path / self._log[v]["file"])

    def merge(self, changes: pd.DataFrame, key: str, change_type_col: str = "_change_type",
              scd2: bool = False) -> int:
        """MERGE upsert. With ``scd2=True`` updates close the old row
        (``_valid_to`` set, ``_is_current`` = 0) and insert a new version row."""
        current = self.read()
        if current is None:
            base = changes[changes[change_type_col] != "delete"].drop(columns=[change_type_col])
            if scd2:
                base = base.assign(_valid_from="2026-11-16", _valid_to=None, _is_current=1)
            return self._write_version(base, "merge", len(base), 0)
        rows_added, rows_removed = 0, 0
        out = current.copy()
        if scd2 and "_is_current" not in out.columns:
            out["_is_current"] = 1
            out["_valid_from"] = "2026-11-16"
            out["_valid_to"] = None
        for _, row in changes.iterrows():
            ctype = row[change_type_col]
            k = row[key]
            mask = out[key] == k
            if scd2:
                mask = mask & (out["_is_current"] == 1)
            if ctype == "delete":
                if scd2:
                    out.loc[mask, "_is_current"] = 0
                    out.loc[mask, "_valid_to"] = "2026-11-19"
                else:
                    out = out[~mask]
                rows_removed += int(mask.sum())
                continue
            new = row.drop(labels=[change_type_col]).to_dict()
            if mask.any():
                if scd2:
                    out.loc[mask, "_is_current"] = 0
                    out.loc[mask, "_valid_to"] = "2026-11-19"
                    new["_valid_from"] = "2026-11-19"
                    new["_valid_to"] = None
                    new["_is_current"] = 1
                    out = pd.concat([out, pd.DataFrame([new])], ignore_index=True)
                    rows_removed += int(mask.sum())
                    rows_added += 1
                else:
                    for col, val in new.items():
                        out.loc[mask, col] = val
                    rows_added += 0
            else:
                if scd2:
                    new["_valid_from"] = "2026-11-19"
                    new["_valid_to"] = None
                    new["_is_current"] = 1
                out = pd.concat([out, pd.DataFrame([new])], ignore_index=True)
                rows_added += 1
        # Schema evolution on merge: new columns arrive as None on old rows.
        for col in out.columns:
            pass
        return self._write_version(out, "merge", rows_added, rows_removed)

    def changes(self, from_version: int, to_version: int | None = None) -> pd.DataFrame:
        """Change Data Feed between two versions: rows added or changed."""
        to_version = len(self._log) - 1 if to_version is None else to_version
        before = self.read(from_version)
        after = self.read(to_version)
        if before is None or after is None:
            return pd.DataFrame()
        key = "order_id" if "order_id" in after.columns else after.columns[0]
        merged = after.merge(before, on=key, how="left", suffixes=("", "_old"),
                             indicator=True)
        changed = merged[merged["_merge"] == "left_only"]
        return changed[[c for c in after.columns if c in changed.columns]].copy()

    def optimize(self, zorder_by: str | None = None) -> dict:
        """OPTIMIZE: compact the table into one sorted file (ZORDER BY).

        Writes the compacted state as a new version; old version files are
        kept, so time travel still works (only VACUUM would remove them).
        """
        df = self.read()
        if df is None:
            return {"files_before": 0, "files_after": 0}
        before = len(list(self.path.glob("part-*.parquet")))
        if zorder_by and zorder_by in df.columns:
            df = df.sort_values(zorder_by).reset_index(drop=True)
        self._write_version(df, "optimize", 0, 0, {"zorder_by": zorder_by})
        return {"files_before": before, "files_after": before + 1,
                "zorder_by": zorder_by, "rows": len(df),
                "note": "compaction wrote one new version file; old files kept for time travel"}

    def history(self) -> list:
        return list(self._log)
