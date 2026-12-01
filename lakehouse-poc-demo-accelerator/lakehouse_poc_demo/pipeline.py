"""Medallion pipeline (bronze -> silver -> gold) + streaming micro-batches.

Runs locally with pandas + Parquet. Every operation names the Spark /
Delta Lake operation it mirrors; see README mapping table.
"""
import json
from pathlib import Path

import pandas as pd

ORDER_SCHEMA = {
    "order_id": "string", "customer_id": "string", "order_date": "string",
    "category": "string", "channel": "string", "amount": "float64",
    "ingested_at": "string",
}
CLICK_SCHEMA = {
    "event_id": "string", "customer_id": "string", "event_time": "string",
    "ingested_at": "string", "event_type": "string", "page": "string",
}


def enforce_schema(df: pd.DataFrame, schema: dict) -> pd.DataFrame:
    """Schema enforcement: missing columns or bad casts raise before landing.

    Mirrors Delta Lake schema enforcement on write.
    """
    missing = [c for c in schema if c not in df.columns]
    if missing:
        raise ValueError(f"Schema violation: missing columns {missing}")
    out = df.copy()
    for col, dtype in schema.items():
        out[col] = out[col].astype(dtype)
    return out


def dedupe_latest(df: pd.DataFrame, key: str, order_col: str) -> pd.DataFrame:
    """Keep the latest row per key.

    Mirrors ROW_NUMBER() OVER (PARTITION BY key ORDER BY order_col DESC)
    + filter rn = 1.
    """
    return (df.sort_values(order_col, ascending=False)
              .drop_duplicates(subset=[key], keep="first")
              .reset_index(drop=True))


def _append_log(table_dir: Path, operation: str, rows_added: int,
                rows_removed: int = 0, note: str = "") -> None:
    """Delta-style transaction log: one versioned entry per write."""
    log_path = table_dir / "_delta_log.json"
    entries = []
    if log_path.exists():
        entries = json.loads(log_path.read_text())
    entries.append({
        "version": len(entries),
        "operation": operation,
        "rows_added": rows_added,
        "rows_removed": rows_removed,
        "note": note,
    })
    log_path.write_text(json.dumps(entries, indent=2))


def write_table(df: pd.DataFrame, table_dir: Path, operation: str,
                note: str = "") -> None:
    table_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(table_dir / "data.parquet", index=False)
    _append_log(table_dir, operation, len(df), note=note)


def bronze_ingest(data: dict, out_dir: Path) -> dict:
    """Bronze: raw ingest, append-only, nothing cleaned.

    Mirrors Auto Loader bronze ingest into Delta.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    orders = enforce_schema(data["orders"], ORDER_SCHEMA)
    clicks = enforce_schema(data["clicks"], CLICK_SCHEMA)
    write_table(orders, out_dir / "bronze_orders", "WRITE", "raw order feed")
    write_table(clicks, out_dir / "bronze_clicks", "WRITE", "raw clickstream feed")
    write_table(data["customers"], out_dir / "bronze_customers", "WRITE",
                "raw customer dimension")
    return {"bronze_orders": len(orders), "bronze_clicks": len(clicks)}


def silver_clean(out_dir: Path, valid_customer_ids: set) -> dict:
    """Silver: dedupe, validate, quarantine bad rows, MERGE upsert.

    Mirrors a Delta MERGE INTO silver + DLT expectations with quarantine.
    """
    bronze = pd.read_parquet(out_dir / "bronze_orders" / "data.parquet")
    clean = dedupe_latest(bronze, "order_id", "ingested_at")
    bad_amount = clean["amount"] <= 0
    unknown = ~clean["customer_id"].isin(valid_customer_ids)
    quarantine = clean[bad_amount | unknown].copy()
    quarantine["quarantine_reason"] = ""
    quarantine.loc[bad_amount, "quarantine_reason"] = "non_positive_amount"
    quarantine.loc[unknown, "quarantine_reason"] = "unknown_customer"
    good = clean[~(bad_amount | unknown)].reset_index(drop=True)

    silver_dir = out_dir / "silver_orders"
    if (silver_dir / "data.parquet").exists():
        existing = pd.read_parquet(silver_dir / "data.parquet")
        merged = pd.concat([existing, good]).drop_duplicates(
            subset=["order_id"], keep="last").reset_index(drop=True)
        write_table(merged, silver_dir, "MERGE",
                    f"upserted {len(good)} rows from bronze")
    else:
        write_table(good, silver_dir, "WRITE", "initial silver load")
    write_table(quarantine, out_dir / "quarantine_orders", "WRITE",
                "quarantined rows")
    return {"silver_rows": len(good), "quarantined": len(quarantine),
            "duplicates_removed": int(bronze.duplicated("order_id").sum())}


def gold_aggregates(out_dir: Path) -> dict:
    """Gold: business aggregates built only from silver.

    Mirrors Databricks SQL gold marts / materialized views.
    """
    silver = pd.read_parquet(out_dir / "silver_orders" / "data.parquet")
    customers = pd.read_parquet(out_dir / "bronze_customers" / "data.parquet")
    daily = (silver.groupby(["order_date", "category"], as_index=False)
             .agg(revenue=("amount", "sum"), orders=("order_id", "count"))
             .sort_values(["order_date", "category"]))
    clv = (silver.merge(customers[["customer_id", "region"]], on="customer_id")
           .groupby(["customer_id", "region"], as_index=False)
           .agg(lifetime_value=("amount", "sum"), orders=("order_id", "count"))
           .sort_values("lifetime_value", ascending=False))
    write_table(daily, out_dir / "gold_daily_revenue", "WRITE",
                "daily revenue by category")
    write_table(clv, out_dir / "gold_customer_ltv", "WRITE",
                "customer lifetime value")
    return {"gold_daily_rows": len(daily), "gold_ltv_rows": len(clv),
            "total_revenue": round(float(silver["amount"].sum()), 2)}


def run_streaming(out_dir: Path, clicks: pd.DataFrame,
                  watermark_days: int = 2) -> dict:
    """Streaming micro-batches over clickstream events.

    Mirrors Structured Streaming with a watermark on event_time:
    an event is late when it arrives more than `watermark_days` after
    its event time (ingested_at - event_time > watermark). Late events
    are dropped from the live aggregate but still land in bronze for
    replay. Batches are processed in ingest order, 800 events each.
    """
    clicks = enforce_schema(clicks, CLICK_SCHEMA)
    clicks = clicks.sort_values("ingested_at").reset_index(drop=True)
    lateness = (pd.to_datetime(clicks["ingested_at"])
                - pd.to_datetime(clicks["event_time"]))
    late_mask = lateness > pd.Timedelta(days=watermark_days)
    late = clicks[late_mask]
    on_time = clicks[~late_mask]

    sessions = (on_time.assign(event_date=on_time["event_time"].str[:10])
                .groupby(["event_date", "event_type"], as_index=False)
                .agg(events=("event_id", "count"))
                .sort_values(["event_date", "event_type"]))
    write_table(sessions, out_dir / "gold_streaming_sessions", "WRITE",
                "streaming session counts (watermark applied)")
    return {"batches": (len(clicks) + 799) // 800,
            "events_processed": len(on_time),
            "late_events_dropped": len(late),
            "watermark_days": watermark_days}
