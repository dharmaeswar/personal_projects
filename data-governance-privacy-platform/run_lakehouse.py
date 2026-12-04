"""End-to-end demo: governed scans over an open lakehouse.

Seeds three tables (Iceberg orders, Delta shopper events, Hudi payments),
commits snapshots with schema evolution, runs governed scans for four
roles, shows partition pruning, time travel, per-engine cost accounting,
and a compaction of many small files. Writes lakehouse_report.txt and
lakehouse_report.json next to this file.

All data is synthetic and seeded in code. No real company or customer
data appears anywhere, and nothing here touches a real lakehouse.
"""

from __future__ import annotations

import json
import os
from typing import Dict, List

from governance.catalog import Column
from governance.classify import CONFIDENTIAL, INTERNAL, RESTRICTED
from governance.lakehouse import (
    CostTracker,
    DataFile,
    GovernedScanner,
    LakehouseCatalog,
    LakehouseTable,
    compact,
    compaction_recommendation,
)

HERE = os.path.dirname(os.path.abspath(__file__))
MIB = 1024 * 1024


def _file(table: str, partition: Dict[str, str], rows: int, mib: int, n: int) -> DataFile:
    part = "_".join(f"{k}={v}" for k, v in partition.items())
    return DataFile(
        path=f"s3://lakehouse/{table}/{part}/part-{n:04d}.parquet",
        partition=dict(partition),
        row_count=rows,
        size_bytes=mib * MIB,
        snapshot_id=0,
    )


def build_demo() -> Dict[str, object]:
    catalog = LakehouseCatalog()
    scanner = GovernedScanner(catalog)
    costs = CostTracker()

    orders = LakehouseTable(
        name="orders",
        namespace="retail",
        table_format="iceberg",
        owner_team="data-governance",
        partition_columns=["order_date"],
        columns=[
            Column("order_id", "string", INTERNAL),
            Column("customer_email", "string", CONFIDENTIAL),
            Column("payment_card", "string", RESTRICTED),
            Column("order_total", "double", INTERNAL),
            Column("order_date", "string", INTERNAL),
        ],
    )
    catalog.register(orders)
    orders.commit_snapshot(
        engine="spark",
        files=[
            _file("orders", {"order_date": "2026-12-01"}, 4, 64, 0),
            _file("orders", {"order_date": "2026-12-02"}, 5, 64, 1),
            _file("orders", {"order_date": "2026-12-03"}, 6, 64, 2),
        ],
        rows_added=15, rows_deleted=0, note="initial load",
    )
    orders.evolve_schema(add_columns=[Column("loyalty_tier", "string", INTERNAL)])
    orders.commit_snapshot(
        engine="trino",
        files=[
            _file("orders", {"order_date": "2026-12-01"}, 4, 64, 0),
            _file("orders", {"order_date": "2026-12-02"}, 5, 64, 1),
            _file("orders", {"order_date": "2026-12-03"}, 6, 64, 2),
            _file("orders", {"order_date": "2026-12-04"}, 5, 64, 3),
        ],
        rows_added=5, rows_deleted=0, note="daily increment + loyalty_tier column",
    )

    events = LakehouseTable(
        name="shopper_events",
        namespace="streaming",
        table_format="delta",
        owner_team="data-platform",
        partition_columns=["event_date"],
        columns=[
            Column("event_id", "string", INTERNAL),
            Column("shopper_id", "string", INTERNAL),
            Column("event_type", "string", INTERNAL),
            Column("event_date", "string", INTERNAL),
        ],
    )
    catalog.register(events)
    events.commit_snapshot(
        engine="flink",
        files=[_file("shopper_events", {"event_date": "2026-12-04"}, 2, 2, i)
               for i in range(60)],
        rows_added=120, rows_deleted=0, note="streaming micro-batches",
    )

    payments = LakehouseTable(
        name="payments",
        namespace="finance",
        table_format="hudi",
        owner_team="finance-eng",
        partition_columns=["region"],
        columns=[
            Column("payment_id", "string", INTERNAL),
            Column("region", "string", INTERNAL),
            Column("amount", "double", INTERNAL),
            Column("account_number", "string", RESTRICTED),
        ],
        retention_days=2555,
        legal_hold=True,
    )
    catalog.register(payments)
    payments.commit_snapshot(
        engine="spark",
        files=[
            _file("payments", {"region": "us-east"}, 4, 96, 0),
            _file("payments", {"region": "us-west"}, 4, 96, 1),
        ],
        rows_added=8, rows_deleted=0, note="settlement load",
    )

    scans = {}
    scans["analyst_orders_pruned"] = scanner.scan(
        "analyst", "reporting", "orders", ["order_id", "order_total"],
        engine="trino", partition_filter={"order_date": "2026-12-03"})
    scans["analyst_orders_restricted"] = scanner.scan(
        "analyst", "reporting", "orders", ["order_id", "payment_card"], engine="trino")
    scans["auditor_orders_masked"] = scanner.scan(
        "auditor", "audit", "orders", ["customer_email", "order_total"], engine="trino")
    scans["engineer_payments"] = scanner.scan(
        "data-engineer", "reporting", "payments", ["account_number", "amount"],
        engine="spark")
    scans["training_on_hold"] = scanner.scan(
        "data-engineer", "model-training", "payments", ["amount"], engine="spark")
    scans["streaming_events"] = scanner.scan(
        "data-engineer", "operations", "shopper_events",
        ["event_id", "event_type"], engine="flink")

    for name, (engine, table) in {
        "analyst_orders_pruned": ("trino", "orders"),
        "auditor_orders_masked": ("trino", "orders"),
        "engineer_payments": ("spark", "payments"),
        "streaming_events": ("flink", "shopper_events"),
    }.items():
        scan = scans[name]
        if scan.allowed:
            costs.record(engine, table, scan.data_scanned_gib)

    time_travel = orders.read_snapshot(1)
    recommendation = compaction_recommendation(events)
    files_before = len(events.current_snapshot.files)
    compacted = compact(events) if recommendation else None
    files_after = len(events.current_snapshot.files)

    report = {
        "tables": catalog.names(),
        "orders_snapshots": len(orders.snapshots),
        "orders_schema_history": list(orders.schema_history),
        "time_travel_snapshot_1_files": len(time_travel.files),
        "scans": {
            name: {
                "allowed": s.allowed,
                "reason": s.reason,
                "masked": s.masked,
                "files_scanned": s.files_scanned,
                "files_pruned": s.files_pruned,
                "rows_returned": s.rows_returned,
                "data_scanned_gib": s.data_scanned_gib,
                "cost_usd": s.cost_usd,
            }
            for name, s in scans.items()
        },
        "total_cost_usd": costs.total_cost(),
        "total_scanned_gib": costs.total_scanned_gib(),
        "cost_by_engine": costs.cost_by_engine(),
        "cost_by_table": costs.cost_by_table(),
        "compaction_recommendation": recommendation,
        "compaction_files_before": files_before,
        "compaction_files_after": files_after,
        "compaction_note": compacted.note if compacted else "",
    }
    return report


def render_text(report: Dict[str, object]) -> str:
    lines = [
        "Lakehouse governance demo",
        f"Tables: {', '.join(report['tables'])}",
        f"orders snapshots: {report['orders_snapshots']} "
        f"(schema: {'; '.join(report['orders_schema_history'])})",
        f"Time travel (orders snapshot 1): {report['time_travel_snapshot_1_files']} files",
        "",
        "Scans:",
    ]
    for name, s in report["scans"].items():
        lines.append(
            f"  {name}: allowed={s['allowed']} masked={s['masked']} "
            f"files={s['files_scanned']} pruned={s['files_pruned']} "
            f"rows={s['rows_returned']} scanned={s['data_scanned_gib']} GiB "
            f"cost=${s['cost_usd']:.4f} — {s['reason']}"
        )
    lines += [
        "",
        f"Total scanned: {report['total_scanned_gib']} GiB, "
        f"total cost: ${report['total_cost_usd']:.4f}",
        f"Cost by engine: {report['cost_by_engine']}",
        f"Cost by table: {report['cost_by_table']}",
        "",
        f"Compaction: {report['compaction_recommendation']}",
        f"  files {report['compaction_files_before']} -> {report['compaction_files_after']}: "
        f"{report['compaction_note']}",
    ]
    return "\n".join(lines) + "\n"


def main() -> Dict[str, object]:
    report = build_demo()
    with open(os.path.join(HERE, "lakehouse_report.txt"), "w") as f:
        f.write(render_text(report))
    with open(os.path.join(HERE, "lakehouse_report.json"), "w") as f:
        json.dump(report, f, indent=2, sort_keys=True)
    print(render_text(report))
    return report


if __name__ == "__main__":
    main()
