"""Run the Delta Lake demo end to end.

Usage: python run_delta.py [--out DIR]
1. Builds silver orders from the seeded bronze data and loads them
   into a Delta table (initial load, version 1).
2. Applies a CDC batch with a MERGE: 5 updated orders, 3 new orders
   (version 2), then a second MERGE that adds a new column with
   mergeSchema (version 3), then deletes 1 cancelled order (version 4).
3. Evolves the schema with a new nullable column (version 5),
   optimizes (compaction, version 6), and vacuums old snapshots.
4. Runs an SCD Type 2 load on the customer dimension (3 region
   changes, 2 new customers).
5. Syncs the current Delta state into the operational store
   (SQLite standing in for PostgreSQL / Lakebase) and does a point lookup.
6. Ingests two new landing files with Auto Loader-style incremental
   load; a second pass reads nothing new.
7. Builds per-customer ML features and records an MLflow-style run log.
Writes delta_report.txt and delta_report.json in the project root.
All data is synthetic and seeded; no Databricks runtime, Delta Lake
engine, Lakebase service, PostgreSQL server, or MLflow server is involved.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from lakehouse.data import (
    generate_customers,
    generate_orders,
    generate_products,
    plant_violations,
)
from lakehouse.delta import (
    DeltaTable,
    OperationalStore,
    build_features,
    load_new_files,
    record_run,
    scd2_apply,
)
from lakehouse.pipeline import build_silver

ROOT = Path(__file__).resolve().parent
AS_OF = "2026-11-29"


def run_demo(root: Path) -> dict:
    out = root / "lakehouse_tables" / "delta_demo"
    # Start clean: the demo is deterministic only from an empty table,
    # otherwise versions, the CDF and the Auto Loader checkpoint accumulate
    # across runs.
    import shutil
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)

    customers = generate_customers()
    products = generate_products()
    bronze = plant_violations(generate_orders())
    silver, quarantine = build_silver(bronze, customers, products)

    # 1. Initial load.
    table = DeltaTable(out / "orders", key="order_id")
    v1 = table.create(silver)

    # 2a. CDC batch 1: 5 updates + 3 inserts.
    current = table.read()
    updates = current.head(5).copy()
    updates["total_amount"] = (updates["total_amount"] + 10.0).round(2)
    updates["region"] = "West"
    new_rows = pd.DataFrame({
        "order_id": ["O90001", "O90002", "O90003"],
        "customer_id": ["C0001", "C0002", "C0003"],
        "product_id": ["P001", "P002", "P003"],
        "order_date": pd.to_datetime(["2026-11-20", "2026-11-21", "2026-11-22"]),
        "quantity": [2, 1, 4],
        "unit_price": [49.99, 120.00, 25.50],
        "total_amount": [99.98, 120.00, 102.00],
        "region": ["West", "Northeast", "South"],
    })
    merge1 = table.merge(pd.concat([updates, new_rows], ignore_index=True))

    # 2b. CDC batch 2: MERGE with a new column (mergeSchema).
    batch2 = current.iloc[5:8].copy()
    batch2["total_amount"] = (batch2["total_amount"] + 5.0).round(2)
    batch2["fulfillment"] = "ship"
    merge2 = table.merge(batch2, merge_schema=True,
                         new_columns={"fulfillment": "ship"})

    # 2c. Cancelled order.
    cancelled = str(current.iloc[10]["order_id"])
    deleted = table.delete([cancelled])

    # 3. Schema evolution, optimize, then time travel BEFORE vacuum
    # (vacuum drops old snapshots, so v1/v2 reads must happen first).
    evolved = table.evolve_schema("channel", default="online")
    optimized = table.optimize()
    as_of_v2 = table.read(version=merge1["version"])
    try:
        as_of_v1 = table.read(version=1)
        time_travel_v1 = True
    except ValueError:
        time_travel_v1 = False
    vacuumed = table.vacuum(retain_versions=2)

    cdf = table.read_change_feed(1, table.current_version())

    # 4. SCD Type 2 on the customer dimension.
    dim = pd.DataFrame({
        "dim_sk": range(1, len(customers) + 1),
        "customer_id": customers["customer_id"],
        "region": customers["region"],
        "valid_from": "2026-01-01",
        "valid_to": [None] * len(customers),
        "is_current": [True] * len(customers),
    })
    dim_source = customers[["customer_id", "region"]].copy()
    changed_ids = customers["customer_id"].iloc[:3].tolist()
    dim_source.loc[dim_source["customer_id"].isin(changed_ids), "region"] = "West"
    extra = pd.DataFrame({
        "customer_id": ["C9001", "C9002"],
        "region": ["Midwest", "South"],
    })
    dim_source = pd.concat([dim_source, extra], ignore_index=True)
    dim2, scd_stats = scd2_apply(dim, dim_source, "customer_id",
                                  ["region"], AS_OF)

    # 5. Operational store sync + point lookup.
    store_path = out / "operational.db"
    if store_path.exists():
        store_path.unlink()
    store = OperationalStore(store_path)
    final = table.read()
    synced = store.sync(final, "orders", "order_id",
                        index_columns=["customer_id"])
    lookup_id = str(final.iloc[0]["order_id"])
    looked_up = store.lookup("orders", "order_id", lookup_id)
    store_rows = store.count("orders")
    store.close()

    # 6. Auto Loader-style incremental ingest.
    landing = out / "landing"
    landing.mkdir(exist_ok=True)
    for name, rows in (("orders_2026-11-28.parquet", 4),
                       ("orders_2026-11-29.parquet", 3)):
        frame = generate_orders(seed=7).head(rows).copy()
        frame["order_id"] = [f"L{i:05d}" for i in range(rows)]
        frame.to_parquet(landing / name, index=False)
    new_data, ingest1 = load_new_files(landing, out / "checkpoint.json")
    _, ingest2 = load_new_files(landing, out / "checkpoint.json")

    # 7. Feature pipeline + MLflow-style run record.
    features = build_features(final, AS_OF)
    run_record = record_run(
        out / "mlflow_run.json", "customer-order-features",
        {"as_of": AS_OF, "source_table": "orders",
         "feature_set": "order_count,total_spend,avg_order_value,"
                        "distinct_products,days_since_last_order"},
        {"customers": len(features),
         "mean_avg_order_value": round(float(features["avg_order_value"].mean()), 2),
         "total_spend": round(float(features["total_spend"].sum()), 2)})

    report = {
        "initial_load": {"version": v1["version"], "rows": len(silver),
                         "quarantined": len(quarantine)},
        "merge_1": merge1,
        "merge_2_merge_schema": merge2,
        "delete": deleted,
        "cancelled_order_id": cancelled,
        "schema_evolution": {"version": evolved["version"],
                             "schema_version": evolved["schema_version"],
                             "columns": evolved["columns"]},
        "optimize": optimized,
        "vacuum": vacuumed,
        "time_travel": {"v2_rows": len(as_of_v2),
                        "v1_readable": time_travel_v1},
        "change_data_feed_rows": len(cdf),
        "cdf_by_type": cdf["change_type"].value_counts().to_dict()
        if len(cdf) else {},
        "scd2": scd_stats,
        "scd2_dim_rows": len(dim2),
        "operational_store": {**synced, "rows": store_rows,
                              "lookup_order_id": lookup_id,
                              "lookup_found": looked_up is not None},
        "auto_loader": {"first_pass": ingest1, "second_pass": ingest2},
        "features": {"customers": len(features),
                     "columns": list(features.columns)},
        "mlflow_run": run_record["run_name"],
        "final_rows": len(final),
        "final_version": table.current_version(),
    }
    (root / "delta_report.json").write_text(json.dumps(report, indent=2))
    lines = [
        "Delta Lake demo (lakehouse-data-quality)",
        f"initial load: version {v1['version']}, {len(silver)} silver rows "
        f"({len(quarantine)} quarantined)",
        f"MERGE 1: +{merge1['inserted']} inserted, {merge1['updated']} updated "
        f"(version {merge1['version']}, {merge1['rows']} rows)",
        f"MERGE 2 (mergeSchema, new column fulfillment): "
        f"+{merge2['inserted']} inserted, {merge2['updated']} updated "
        f"(version {merge2['version']})",
        f"DELETE: {deleted['deleted']} cancelled order {cancelled} "
        f"(version {deleted['version']})",
        f"schema evolution: channel added, schema version "
        f"{evolved['schema_version']} (version {evolved['version']})",
        f"OPTIMIZE: version {optimized['version']}, {optimized['rows']} rows",
        f"VACUUM: {vacuumed['snapshots_removed']} old snapshots removed, "
        f"retained from version {vacuumed['retained_from_version']}",
        f"time travel: version {merge1['version']} reads {len(as_of_v2)} rows; "
        f"version 1 readable: {time_travel_v1}",
        f"Change Data Feed: {len(cdf)} change rows {report['cdf_by_type']}",
        f"SCD Type 2: {scd_stats}, dim now {len(dim2)} rows",
        f"operational store: {synced['rows_upserted']} rows upserted, "
        f"{store_rows} rows, lookup {lookup_id} found: {looked_up is not None}",
        f"Auto Loader: first pass {ingest1['files_read']} files / "
        f"{ingest1['rows']} rows; second pass {ingest2['files_read']} files / "
        f"{ingest2['rows']} rows",
        f"features: {len(features)} customers, "
        f"mean avg order value ${run_record['metrics']['mean_avg_order_value']}",
        f"final: {len(final)} rows at version {table.current_version()}",
    ]
    (root / "delta_report.txt").write_text("\n".join(lines) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    report = run_demo(args.out or ROOT)
    print((ROOT / "delta_report.txt").read_text())


if __name__ == "__main__":
    main()
