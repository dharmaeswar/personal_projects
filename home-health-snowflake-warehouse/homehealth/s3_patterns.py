"""AWS S3 -> Snowflake ingestion patterns (added Dec 17, 2026).

Mirrors the production pattern for batch data products: source files land
in S3 under date partitions, a manifest makes COPY idempotent (a file
already loaded is never loaded twice, so retries and backfills are
safe), a data contract is checked before load, and simple advisors pick
a clustering key and warehouse size from observed data shape instead of
guessing. Pure Python, no AWS/Snowflake account needed; the matching
Snowflake SQL is in sql/04_s3_copy_patterns.sql.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field


def s3_partition_key(dataset: str, dt: str, filename: str) -> str:
    """Hive-style partitioned S3 key: dataset/dt=YYYY-MM-DD/filename."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dt):
        raise ValueError(f"dt must be YYYY-MM-DD, got {dt!r}")
    if "/" in filename or not filename:
        raise ValueError("filename must be a bare file name")
    return f"{dataset.strip('/')}/dt={dt}/{filename}"


@dataclass
class LoadManifest:
    """Idempotent COPY manifest: each S3 file loads at most once."""

    loaded: dict[str, str] = field(default_factory=dict)  # key -> sha256

    @staticmethod
    def digest(content: bytes) -> str:
        return hashlib.sha256(content).hexdigest()

    def plan(self, files: dict[str, bytes]) -> dict[str, list[str]]:
        """Split candidate files into load / skip-duplicate / conflict.

        Same key + same content = duplicate (safe retry/backfill, skip).
        Same key + different content = conflict (never silently reload).
        """
        out: dict[str, list[str]] = {"load": [], "skip": [], "conflict": []}
        for key in sorted(files):
            d = self.digest(files[key])
            if key not in self.loaded:
                out["load"].append(key)
            elif self.loaded[key] == d:
                out["skip"].append(key)
            else:
                out["conflict"].append(key)
        return out

    def record(self, files: dict[str, bytes], keys: list[str]) -> None:
        for key in keys:
            self.loaded[key] = self.digest(files[key])


def check_contract(rows: list[dict], contract: dict[str, type]) -> list[str]:
    """Data-contract check: required columns present, right types, no nulls
    in contract columns. Returns human-readable violations (empty = pass)."""
    problems: list[str] = []
    for i, row in enumerate(rows):
        for col, typ in contract.items():
            if col not in row:
                problems.append(f"row {i}: missing column {col}")
            elif row[col] is None:
                problems.append(f"row {i}: {col} is null")
            elif not isinstance(row[col], typ) or (
                typ is int and isinstance(row[col], bool)
            ):
                problems.append(
                    f"row {i}: {col} expected {typ.__name__}, "
                    f"got {type(row[col]).__name__}"
                )
    return problems


def recommend_clustering(columns: list[dict]) -> str | None:
    """Pick a clustering key: the date column most queries filter on.

    Each column dict: name, is_date, filter_share (0-1 of queries that
    filter on it), cardinality. Returns None when no column is filtered
    often enough to justify clustering cost (micro-partition pruning
    already helps), which is the honest default for small tables.
    """
    candidates = [
        c for c in columns if c.get("is_date") and c.get("filter_share", 0) >= 0.5
    ]
    if not candidates:
        return None
    best = max(candidates, key=lambda c: c["filter_share"])
    return best["name"]


def recommend_warehouse(rows_per_day: int, concurrent_queries: int) -> dict:
    """Warehouse sizing advisor: smallest size that fits, with auto-suspend.

    Deliberately conservative on cost: scale up only on volume or
    concurrency, always auto-suspend after 60s idle, and isolate
    workloads by recommending a separate warehouse past 8 concurrent
    queries instead of one oversized warehouse.
    """
    if rows_per_day < 0 or concurrent_queries < 0:
        raise ValueError("inputs must be non-negative")
    if rows_per_day <= 1_000_000 and concurrent_queries <= 4:
        size = "X-SMALL"
    elif rows_per_day <= 50_000_000 and concurrent_queries <= 8:
        size = "SMALL"
    elif rows_per_day <= 500_000_000:
        size = "MEDIUM"
    else:
        size = "LARGE"
    return {
        "size": size,
        "auto_suspend_seconds": 60,
        "workload_isolation": concurrent_queries > 8,
    }
