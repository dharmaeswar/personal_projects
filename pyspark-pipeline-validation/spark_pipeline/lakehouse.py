"""Medallion lakehouse ingest: S3-style landing -> bronze -> silver -> gold.

Mirrors a Databricks job on AWS:

  landing   two extract files dropped in an S3-style landing zone: a full
            day-1 snapshot and a day-2 incremental with inserts, updates
            and stale (out-of-order) updates
  bronze    raw extracts appended as-is, with source file + load timestamp
  silver    Delta-style MERGE upsert on txn_id: the row with the newest
            updated_at wins; stale updates are counted and ignored
  gold      daily aggregates by txn_date x txn_type, reconciled to silver
  manifest  a Databricks-Jobs-style run record (tasks, row counts, timings)

All data is synthetic and deterministic (no RNG): 120 base transactions,
then an incremental batch of 20 inserts, 10 updates and 3 stale updates.
"""
import json
import time
from pathlib import Path

import pandas as pd

TXN_TYPES = ["ACH", "WIRE", "CARD", "FEE"]
BASE_DATE = "2026-11-10"
ACCOUNTS = [f"ACCT-{1000 + i}" for i in range(12)]


def _base_rows():
    """Day-1 full snapshot: 120 posted transactions over 5 days."""
    rows = []
    dates = pd.date_range(BASE_DATE, periods=5, freq="D")
    for i in range(120):
        ttype = TXN_TYPES[i % len(TXN_TYPES)]
        amount = round(25.0 + (i * 37 % 900) + (i % 7) * 0.35, 2)
        if ttype == "FEE":
            amount = -amount
        rows.append(
            {
                "txn_id": f"TXN-{i + 1:06d}",
                "account_id": ACCOUNTS[i % len(ACCOUNTS)],
                "txn_date": str(dates[i % len(dates)].date()),
                "txn_type": ttype,
                "amount": amount,
                "currency": "USD",
                "status": "POSTED",
                "updated_at": "2026-11-15T06:00:00",
            }
        )
    return rows


def _incremental_rows():
    """Day-2 incremental: 20 inserts, 10 updates, 3 stale updates."""
    rows = []
    # 20 brand-new transactions dated 2026-11-15.
    for j in range(20):
        ttype = TXN_TYPES[(j + 1) % len(TXN_TYPES)]
        amount = round(40.0 + (j * 53 % 700) + (j % 5) * 0.45, 2)
        if ttype == "FEE":
            amount = -amount
        rows.append(
            {
                "txn_id": f"TXN-{121 + j:06d}",
                "account_id": ACCOUNTS[(j + 3) % len(ACCOUNTS)],
                "txn_date": "2026-11-15",
                "txn_type": ttype,
                "amount": amount,
                "currency": "USD",
                "status": "POSTED",
                "updated_at": "2026-11-16T06:00:00",
            }
        )
    # 10 updates to existing rows: 5 amount corrections, 5 status flips
    # POSTED -> RETURNED (amount negated, as a return posts back).
    base = {r["txn_id"]: r for r in _base_rows()}
    for k in range(10):
        txn_id = f"TXN-{5 + k * 11:06d}"
        row = dict(base[txn_id])
        if k < 5:
            row["amount"] = round(row["amount"] * 1.10, 2)
        else:
            row["status"] = "RETURNED"
            row["amount"] = -abs(row["amount"])
        row["updated_at"] = "2026-11-16T06:00:00"
        rows.append(row)
    # 3 stale updates: older updated_at than the snapshot — must be ignored.
    for k in range(3):
        txn_id = f"TXN-{2 + k * 17:06d}"
        row = dict(base[txn_id])
        row["amount"] = 999999.99
        row["updated_at"] = "2026-11-14T06:00:00"
        rows.append(row)
    return rows


def generate_landing_batches():
    """Returns (batch1, batch2) as DataFrames, the two landing extracts."""
    return pd.DataFrame(_base_rows()), pd.DataFrame(_incremental_rows())


def merge_into_silver(existing, incoming):
    """Delta MERGE-style upsert on txn_id, newest updated_at wins.

    Mirrors: MERGE INTO silver USING incoming ON txn_id
             WHEN MATCHED AND incoming.updated_at > silver.updated_at
               THEN UPDATE SET *
             WHEN NOT MATCHED THEN INSERT *

    Returns (silver_df, stats) with inserted / updated / stale_ignored.
    """
    incoming = incoming.copy()
    if existing is None or len(existing) == 0:
        silver = incoming.sort_values("txn_id").reset_index(drop=True)
        return silver, {"inserted": len(incoming), "updated": 0, "stale_ignored": 0}

    records = {row["txn_id"]: row for row in existing.to_dict("records")}
    inserted = updated = stale = 0
    for row in incoming.to_dict("records"):
        tid = row["txn_id"]
        if tid not in records:
            records[tid] = row
            inserted += 1
        elif row["updated_at"] > records[tid]["updated_at"]:
            records[tid] = row
            updated += 1
        else:
            stale += 1
    silver = pd.DataFrame(list(records.values())).sort_values("txn_id").reset_index(drop=True)
    return silver, {"inserted": inserted, "updated": updated, "stale_ignored": stale}


def build_gold(silver):
    """Gold: daily aggregates by txn_date x txn_type (groupBy.agg)."""
    gold = (
        silver.groupby(["txn_date", "txn_type"])
        .agg(txn_count=("txn_id", "count"), total_amount=("amount", "sum"))
        .reset_index()
    )
    gold["total_amount"] = gold["total_amount"].round(2)
    return gold.sort_values(["txn_date", "txn_type"]).reset_index(drop=True)


def reconcile_lakehouse(silver, gold):
    """Gold totals must match silver totals exactly (count and amount)."""
    return (
        int(gold["txn_count"].sum()) == len(silver)
        and abs(float(gold["total_amount"].sum()) - float(silver["amount"].sum())) < 0.01
    )


def _dir_bytes(path):
    """Total bytes of every file under path (a file or a directory)."""
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def storage_summary(tables_dir):
    """On-disk Parquet size per medallion layer, in bytes.

    The cost-effectiveness signal for the storage duty: bronze keeps both
    extracts as-is, silver holds one row per txn_id (partitioned by
    txn_date), gold holds only the daily aggregates. Returns per-layer
    bytes plus the total. Only measures files that exist.
    """
    tables_dir = Path(tables_dir)
    layers = {
        "bronze_bytes": tables_dir / "bronze.parquet",
        "silver_bytes": tables_dir / "silver.parquet",
        "silver_partitioned_bytes": tables_dir / "silver_partitioned",
        "gold_bytes": tables_dir / "gold.parquet",
    }
    summary = {name: _dir_bytes(p) for name, p in layers.items() if p.exists()}
    summary["total_bytes"] = sum(summary.values())
    return summary


def run_lakehouse(out_dir):
    """Run bronze -> silver -> gold and write tables + job manifest."""
    out_dir = Path(out_dir)
    tables = out_dir / "lakehouse_tables"
    tables.mkdir(parents=True, exist_ok=True)

    tasks = []

    t0 = time.perf_counter()
    batch1, batch2 = generate_landing_batches()
    bronze = pd.concat(
        [
            batch1.assign(source_file="landing/day1_full_extract.csv", load_ts="2026-11-15T06:05:00"),
            batch2.assign(source_file="landing/day2_incremental.csv", load_ts="2026-11-16T06:05:00"),
        ],
        ignore_index=True,
    )
    bronze.to_parquet(tables / "bronze.parquet", index=False)
    tasks.append({"task_key": "bronze_ingest", "rows_out": len(bronze),
                  "duration_ms": round((time.perf_counter() - t0) * 1000, 1)})

    t0 = time.perf_counter()
    silver, stats1 = merge_into_silver(None, batch1)
    silver, stats2 = merge_into_silver(silver, batch2)
    silver.to_parquet(tables / "silver.parquet", index=False)
    # Partitioned write: one directory per txn_date, like partitionBy("txn_date").
    silver.to_parquet(tables / "silver_partitioned", partition_cols=["txn_date"], index=False)
    merge_stats = {
        "inserted": stats1["inserted"] + stats2["inserted"],
        "updated": stats1["updated"] + stats2["updated"],
        "stale_ignored": stats1["stale_ignored"] + stats2["stale_ignored"],
    }
    tasks.append({"task_key": "silver_merge", "rows_out": len(silver),
                  "duration_ms": round((time.perf_counter() - t0) * 1000, 1)})

    t0 = time.perf_counter()
    gold = build_gold(silver)
    gold.to_parquet(tables / "gold.parquet", index=False)
    reconciliation = reconcile_lakehouse(silver, gold)
    tasks.append({"task_key": "gold_build", "rows_out": len(gold),
                  "duration_ms": round((time.perf_counter() - t0) * 1000, 1)})

    partitions = sorted(silver["txn_date"].unique().tolist())
    summary = {
        "bronze_rows": len(bronze),
        "silver_rows": len(silver),
        "gold_rows": len(gold),
        "partitions": len(partitions),
        "merge": merge_stats,
        "silver_total_amount": round(float(silver["amount"].sum()), 2),
        "reconciliation_passed": reconciliation,
        "storage": storage_summary(tables),
    }
    manifest = {
        "job_name": "lakehouse-medallion-ingest",
        "run_id": "local-2026-11-16",
        "tasks": tasks,
        "summary": summary,
    }
    (tables / "job_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return summary


def render_lakehouse_report(summary):
    m = summary["merge"]
    lines = [
        "PySpark Pipeline Validation — lakehouse (medallion) run report",
        f"Bronze rows (both extracts): {summary['bronze_rows']}",
        f"Silver rows after MERGE: {summary['silver_rows']}",
        f"Merge: inserted={m['inserted']} updated={m['updated']} stale_ignored={m['stale_ignored']}",
        f"Gold aggregate rows: {summary['gold_rows']}",
        f"Silver partitions (by txn_date): {summary['partitions']}",
        f"Silver total amount: ${summary['silver_total_amount']:,.2f}",
        f"Reconciliation gold vs silver: {'PASS' if summary['reconciliation_passed'] else 'FAIL'}",
    ]
    storage = summary.get("storage")
    if storage:
        lines.append(
            f"Storage on disk: bronze={storage.get('bronze_bytes', 0):,} B, "
            f"silver={storage.get('silver_bytes', 0):,} B, "
            f"gold={storage.get('gold_bytes', 0):,} B "
            f"(total={storage.get('total_bytes', 0):,} B)"
        )
    return "\n".join(lines) + "\n"
