"""End-to-end demo of the Iceberg-style open table format module.

Seeded synthetic orders only. Writes iceberg_report.txt next to this
file; table data lives in a temp directory and is discarded.
"""

import random
import tempfile
from pathlib import Path

from lakehouse.iceberg import (
    Catalog, CommitConflict, Field, IcebergTable, PartitionField, Schema,
)

REGIONS = ["us-east", "us-west", "eu-central"]


def seeded_orders(n=300, seed=42):
    rng = random.Random(seed)
    return [{"order_id": i + 1,
             "region": rng.choice(REGIONS),
             "amount": round(rng.uniform(5, 500), 2),
             "ordered_at": f"2026-12-{rng.randint(1, 10):02d}T09:00:00"}
            for i in range(n)]


def main() -> str:
    lines = ["Iceberg-style open table format demo (synthetic, seed 42)"]
    with tempfile.TemporaryDirectory() as tmp:
        schema = Schema(0, [Field(1, "order_id", "long", required=True),
                            Field(2, "region", "string", required=True),
                            Field(3, "amount", "double"),
                            Field(4, "ordered_at", "string")])
        table = IcebergTable(Path(tmp) / "orders", "analytics.orders",
                             schema,
                             [PartitionField("region"),
                              PartitionField("ordered_at", "day")])
        orders = seeded_orders()
        s1 = table.append(orders[:200])
        s2 = table.append(orders[200:], expected_snapshot_id=s1)
        lines.append(f"appended 300 rows in 2 commits; snapshots "
                     f"{s1} -> {s2}")
        lines.append(f"time travel to {s1}: "
                     f"{len(table.scan(snapshot_id=s1))} rows")

        plan = table.plan_scan({"region": ("eq", "us-west"),
                                "amount": ("gt", 450.0)})
        lines.append(f"scan plan region=us-west amount>450: "
                     f"{plan.files_scanned} files scanned, "
                     f"{plan.files_pruned_by_partition} pruned by "
                     f"partition, {plan.files_pruned_by_bounds} pruned "
                     f"by column bounds")

        table.add_column("channel", "string")
        lines.append("schema evolution: added channel (new field id), "
                     "history not rewritten")

        try:
            table.append([{"order_id": 999, "region": "us-east",
                           "amount": 1.0,
                           "ordered_at": "2026-12-11T09:00:00"}],
                         expected_snapshot_id=s1)
        except CommitConflict as exc:
            lines.append(f"optimistic concurrency: stale commit "
                         f"rejected ({exc})")

        result = table.expire_snapshots(retain_last=1)
        lines.append(f"governance: expired "
                     f"{len(result['expired-snapshots'])} snapshots, "
                     f"{len(result['orphan-files'])} orphan files")

        catalog = Catalog()
        catalog.register(table)
        lines.append(f"catalog: {catalog.list_tables()}")
    report = "\n".join(lines) + "\n"
    Path(__file__).with_name("iceberg_report.txt").write_text(report)
    return report


if __name__ == "__main__":
    print(main(), end="")
