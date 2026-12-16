"""Data audit + dimensional quality gates + Parquet partition plan.

Added Dec 16, 2026 for a Data Engineer (Hybrid) role focused on
analytics data products: dimensional and relational data models,
data-quality root-cause analysis and data audits, PII-aware handling,
and data-lake layout (Parquet partitioning) for batch and real-time
consumers (analytics / data science / ML, Power BI / Tableau).

Honest limits: synthetic, stdlib-only, local. This module audits rows
already loaded into the warehouse star schema and *plans* a Parquet
partition layout; it does not write Parquet, run Spark/Databricks, or
connect to Power BI, Tableau, or Business Objects. PII handling is a
classification + masking plan over column names, not a compliance
certification. No production data lake is claimed.
"""
from __future__ import annotations

import sqlite3
from collections import Counter

PII_HINTS = ("email", "ssn", "social", "phone", "name", "address",
             "dob", "birth", "account_number", "member_id", "tax")


def classify_columns(columns: list[str]) -> dict[str, str]:
    """Tag each column PII / restricted / public by name hints.

    PII columns must be masked or tokenised before analytics/BI use;
    the audit fails a publish gate if a PII column is exposed raw.
    """
    out = {}
    for col in columns:
        low = col.lower()
        if any(h in low for h in PII_HINTS):
            out[col] = "PII"
        elif low.endswith("_key") or low.endswith("_id"):
            out[col] = "restricted"
        else:
            out[col] = "public"
    return out


def masking_plan(columns: list[str]) -> list[dict]:
    """One action per non-public column: mask PII, hash restricted keys."""
    classes = classify_columns(columns)
    plan = []
    for col, cls in classes.items():
        if cls == "PII":
            plan.append({"column": col, "class": cls,
                         "action": "mask_or_tokenise_before_publish"})
        elif cls == "restricted":
            plan.append({"column": col, "class": cls,
                         "action": "hash_for_analytics_join_only"})
    return plan


def audit_fact_grain(conn: sqlite3.Connection) -> dict:
    """Grain audit: one fact row per source event; duplicates grouped.

    Root-cause grouping: duplicate event_ids are counted and sampled
    so an engineer can trace the upstream replay instead of guessing.
    """
    dupes = conn.execute(
        """SELECT event_id, COUNT(*) AS n FROM fact_service_usage
           GROUP BY event_id HAVING COUNT(*) > 1 ORDER BY n DESC"""
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) AS n FROM fact_service_usage").fetchone()["n"]
    return {
        "name": "fact_grain_one_row_per_event",
        "passed": len(dupes) == 0,
        "fact_rows": total,
        "duplicate_event_ids": len(dupes),
        "root_cause": ("upstream_replay_or_non_idempotent_load"
                       if dupes else None),
        "sample": [dict(r) for r in dupes[:5]],
    }


def audit_orphan_dimensions(conn: sqlite3.Connection) -> dict:
    """Orphan FK audit with root cause per dimension.

    A fact pointing at a missing dimension breaks dimensional joins
    for BI; grouping by dimension shows which reference feed is late.
    """
    dims = [("date", "date_key", "dim_date"),
            ("service", "service_key", "dim_service"),
            ("account", "account_key", "dim_account"),
            ("region", "region_key", "dim_region")]
    orphans = {}
    for label, key, table in dims:
        n = conn.execute(
            f"""SELECT COUNT(*) AS n FROM fact_service_usage f
                LEFT JOIN {table} d ON d.{key} = f.{key}
                WHERE d.{key} IS NULL""").fetchone()["n"]
        if n:
            orphans[label] = {"orphan_rows": n,
                              "root_cause": f"late_or_missing_{label}_reference_feed"}
    return {"name": "no_orphan_dimension_keys",
            "passed": not orphans, "orphans_by_dimension": orphans}


def audit_measure_sanity(conn: sqlite3.Connection) -> dict:
    """Measure audit: negative/null measures, grouped by service."""
    rows = conn.execute(
        """SELECT s.service_code, COUNT(*) AS n
           FROM fact_service_usage f
           JOIN dim_service s ON s.service_key = f.service_key
           WHERE f.usage_qty IS NULL OR f.cost_usd IS NULL
              OR f.usage_qty < 0 OR f.cost_usd < 0
           GROUP BY s.service_code""").fetchall()
    bad = sum(r["n"] for r in rows)
    return {"name": "measures_non_negative_and_present",
            "passed": bad == 0, "bad_rows": bad,
            "by_service": {r["service_code"]: r["n"] for r in rows}}


def parquet_partition_plan(rows_per_day: int, avg_row_bytes: int,
                           partition_by: tuple[str, ...] = ("usage_date", "region"),
                           target_file_mb: int = 128) -> dict:
    """Plan a data-lake Parquet layout; no files are written.

    Chooses files-per-partition so each file lands near the target
    size (avoiding the small-files problem), and states the pruning
    predicate a BI/ML query must supply to skip partitions.
    """
    if rows_per_day <= 0 or avg_row_bytes <= 0:
        raise ValueError("rows_per_day and avg_row_bytes must be positive")
    bytes_per_day = rows_per_day * avg_row_bytes
    target = target_file_mb * 1024 * 1024
    files = max(1, round(bytes_per_day / target))
    return {
        "format": "parquet",
        "partition_by": list(partition_by),
        "files_per_day_partition": files,
        "estimated_mb_per_day": round(bytes_per_day / (1024 * 1024), 2),
        "estimated_mb_per_file": round(bytes_per_day / files / (1024 * 1024), 2),
        "target_file_mb": target_file_mb,
        "pruning_predicate": " AND ".join(
            f"{c} = ?" for c in partition_by),
        "note": "plan only; no Parquet written, no Spark/Databricks run claimed",
    }


def publish_gate(audits: list[dict], exposed_columns: list[str]) -> dict:
    """CI/CD-style gate for a data product: publish only if audits pass
    and no PII column is exposed raw to analytics/BI consumers."""
    failed = [a["name"] for a in audits if not a["passed"]]
    pii_exposed = [c for c, cls in classify_columns(exposed_columns).items()
                   if cls == "PII"]
    reasons = ([f"audit_failed:{n}" for n in failed]
               + [f"pii_exposed:{c}" for c in pii_exposed])
    return {"publish": not reasons, "blocked_reasons": reasons,
            "masking_plan": masking_plan(exposed_columns)}


def run_data_audit(conn: sqlite3.Connection,
                   exposed_columns: list[str] | None = None) -> dict:
    audits = [audit_fact_grain(conn), audit_orphan_dimensions(conn),
              audit_measure_sanity(conn)]
    cols = exposed_columns or ["event_id", "usage_qty", "cost_usd",
                                "account_key", "region_key"]
    return {"audits": audits,
            "gate": publish_gate(audits, cols),
            "column_classes": classify_columns(cols)}
