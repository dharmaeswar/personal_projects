"""Auto Loader-style bronze ingest + silver dimensional model.

Bronze mirrors Databricks Auto Loader: new files arriving in a landing
directory are picked up incrementally, tracked in a checkpoint so a re-run
never reprocesses a file, and written raw (append-only) partitioned by
arrival date. Bad rows are quarantined with a reason, never silently
dropped.

Silver mirrors the Delta Lake MERGE / SCD Type 2 / schema-evolution work
in ``delta.py``: ``dim_title_order`` is an SCD Type 2 dimension fed by the
CDC change feeds, ``fact_escrow`` and ``fact_recording`` are append-only
facts with referential-integrity checks against the dimension.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .delta import DeltaTable

QUARANTINE_REASONS = ("missing_parcel_id", "non_positive_loan_amount",
                      "unknown_order_id", "duplicate_row")


def _quarantine_check_orders(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    bad = pd.DataFrame(columns=list(df.columns) + ["quarantine_reason"])
    good = df.copy()
    mask_missing = good["parcel_id"].isna()
    if mask_missing.any():
        q = good[mask_missing].copy()
        q["quarantine_reason"] = "missing_parcel_id"
        bad = pd.concat([bad, q], ignore_index=True)
        good = good[~mask_missing]
    mask_amount = good["loan_amount"] <= 0
    if mask_amount.any():
        q = good[mask_amount].copy()
        q["quarantine_reason"] = "non_positive_loan_amount"
        bad = pd.concat([bad, q], ignore_index=True)
        good = good[~mask_amount]
    dup = good.duplicated(subset=["order_id", "parcel_id", "order_date"], keep="first")
    if dup.any():
        q = good[dup].copy()
        q["quarantine_reason"] = "duplicate_row"
        bad = pd.concat([bad, q], ignore_index=True)
        good = good[~dup]
    return good.reset_index(drop=True), bad.reset_index(drop=True)


def _quarantine_check_recordings(df: pd.DataFrame, known_orders: set) -> tuple[pd.DataFrame, pd.DataFrame]:
    bad = pd.DataFrame(columns=list(df.columns) + ["quarantine_reason"])
    good = df.copy()
    mask = ~good["order_id"].isin(known_orders)
    if mask.any():
        q = good[mask].copy()
        q["quarantine_reason"] = "unknown_order_id"
        bad = pd.concat([bad, q], ignore_index=True)
        good = good[~mask]
    return good.reset_index(drop=True), bad.reset_index(drop=True)


def ingest_batch(name: str, df: pd.DataFrame, landing_file: str,
                 bronze_dir: Path, arrival_date: str) -> dict:
    """Ingest one landed file into bronze (Auto Loader semantics).

    Returns row counts + quarantine. Re-running with the same
    ``landing_file`` is a no-op: the checkpoint already lists it.
    """
    bronze_dir = Path(bronze_dir)
    checkpoint = bronze_dir / "_checkpoint.json"
    seen = json.loads(checkpoint.read_text()) if checkpoint.exists() else []
    if landing_file in seen:
        return {"table": name, "file": landing_file, "skipped": True,
                "rows_written": 0, "rows_quarantined": 0}
    if name == "orders":
        good, bad = _quarantine_check_orders(df)
    elif name == "recordings":
        good, bad = df, pd.DataFrame(columns=list(df.columns) + ["quarantine_reason"])
    else:
        good, bad = df, pd.DataFrame(columns=list(df.columns) + ["quarantine_reason"])
    out_dir = bronze_dir / name / f"arrival_date={arrival_date}"
    out_dir.mkdir(parents=True, exist_ok=True)
    good.to_parquet(out_dir / f"{Path(landing_file).stem}.parquet", index=False)
    if len(bad):
        qdir = bronze_dir / "_quarantine" / name
        qdir.mkdir(parents=True, exist_ok=True)
        bad.to_parquet(qdir / f"{Path(landing_file).stem}.parquet", index=False)
    seen.append(landing_file)
    checkpoint.write_text(json.dumps(seen, indent=2))
    return {"table": name, "file": landing_file, "skipped": False,
            "rows_written": len(good), "rows_quarantined": len(bad),
            "quarantine_reasons": bad["quarantine_reason"].value_counts().to_dict()
            if len(bad) else {}}


def build_silver(bronze_orders: pd.DataFrame, cdc_day2: pd.DataFrame,
                 cdc_day3: pd.DataFrame, escrow: pd.DataFrame,
                 parcels: pd.DataFrame, recordings: pd.DataFrame,
                 silver_dir: Path) -> dict:
    """Bronze -> silver: SCD Type 2 title-order dimension + facts.

    ``bronze_orders`` is the day-1 load (already quarantine-cleaned).
    The CDC feeds are applied with Delta MERGE; the day-3 feed carries the
    new ``wire_fraud_hold_flag`` column, which schema-evolves the table.
    """
    silver_dir = Path(silver_dir)
    dim = DeltaTable(silver_dir / "dim_title_order")
    base = bronze_orders.drop_duplicates(subset=["order_id"], keep="first")
    v0 = dim.merge(base.assign(_change_type="insert"), key="order_id", scd2=True)
    v1 = dim.merge(cdc_day2, key="order_id", scd2=True)
    v2 = dim.merge(cdc_day3, key="order_id", scd2=True)
    dim.optimize(zorder_by="parcel_id")

    current = dim.read()
    current_orders = current[current["_is_current"] == 1]
    known = set(current_orders["order_id"])

    fact_escrow = DeltaTable(silver_dir / "fact_escrow")
    fact_escrow.append(escrow[escrow["order_id"].isin(known)])
    fact_rec = DeltaTable(silver_dir / "fact_recording")
    good_rec, bad_rec = _quarantine_check_recordings(recordings, known)
    fact_rec.append(good_rec)
    dim_parcel = DeltaTable(silver_dir / "dim_parcel")
    dim_parcel.append(parcels)

    return {
        "dim_title_order_versions": [v0, v1, v2],
        "dim_title_order_rows": len(current),
        "dim_title_order_current_rows": len(current_orders),
        "dim_title_order_columns": list(current.columns),
        "schema_evolution_new_column": "wire_fraud_hold_flag" in current.columns,
        "fact_escrow_rows": len(escrow[escrow["order_id"].isin(known)]),
        "fact_recording_rows": len(good_rec),
        "fact_recording_quarantined": len(bad_rec),
        "dim_parcel_rows": len(parcels),
        "history": dim.history(),
    }
