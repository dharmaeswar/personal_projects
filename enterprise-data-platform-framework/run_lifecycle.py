"""Demo: commercial sales pipeline plus Data Lifecycle Management.

Synthetic, seeded commercial data for an electrophysiology device
business: territory sales (territory, product, units, revenue) flow
from a CSV source through bronze, transforms, a quality gate and into
the silver lake. Then the lifecycle layer takes over: a retention
policy, a named steward, a change request that adds a ``channel``
column (approved by the steward, then applied), and an append-only
audit log of every step. No network, no Fabric/Azure calls, no real
company or customer data.
"""
from __future__ import annotations

import csv
import os
import random
import tempfile

from data_platform import DataPlatform
from data_platform.lifecycle import (
    AuditLog,
    ChangeControl,
    RetentionPolicy,
    Stewardship,
    lifecycle_report,
    retention_action,
)

TERRITORIES = ["MN-MINNEAPOLIS", "MN-ST-PAUL", "TX-AUSTIN", "TX-DALLAS",
               "TX-HOUSTON"]
PRODUCTS = ["TACTIFLEX", "ENSITE-X", "OPTRELL", "VIEWMATE"]


def make_source_csv(path: str, rows: int = 80, seed: int = 7) -> None:
    rng = random.Random(seed)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["territory", "product", "units", "revenue", "as_of_date"])
        for _ in range(rows):
            writer.writerow([
                rng.choice(TERRITORIES),
                rng.choice(PRODUCTS),
                rng.randint(1, 40),
                round(rng.uniform(5000.0, 180000.0), 2),
                "2026-12-03",
            ])
        # Deliberate defects the quality gate must catch, not hide.
        # TX-EL-PASO is outside the seeded territories, so these keys
        # cannot collide with random rows and survive dedupe to the gate.
        writer.writerow(["TX-EL-PASO", "TACTIFLEX", -3, 42000.0, "2026-12-03"])  # negative units
        writer.writerow(["TX-EL-PASO", "ENSITE-X", 12, 0.0, "2026-12-03"])       # zero revenue
        writer.writerow(["MN-MINNEAPOLIS", "OPTRELL", 5, 61000.0, "2026-12-03"])  # dup key: dedupe drops one
        writer.writerow(["MN-MINNEAPOLIS", "OPTRELL", 5, 61000.0, "2026-12-03"])


SALES_PIPELINE = {
    "name": "commercial-sales-daily",
    "source": "sales_csv",
    "max_retries": 2,
    "transforms": [
        {"name": "cast_types", "params": {"casts": {"units": "int", "revenue": "float"}}},
        {"name": "dedupe", "params": {"keys": ["territory", "product", "as_of_date"]}},
        {"name": "add_column", "params": {"field": "avg_unit_price", "expression": "revenue / units"}},
    ],
    "quality": [
        {"name": "not_null", "field": "territory"},
        {"name": "not_null", "field": "product"},
        {"name": "range", "field": "units", "minimum": 1, "maximum": None},
        {"name": "range", "field": "revenue", "minimum": 0.01, "maximum": None},
    ],
    "sink": {"zone": "silver", "dataset": "commercial_sales"},
}


def main() -> None:
    workdir = tempfile.mkdtemp(prefix="edpf-lifecycle-demo-")
    source = os.path.join(workdir, "sales.csv")
    make_source_csv(source)
    platform = DataPlatform(os.path.join(workdir, "lake"))
    platform.register_file_source("sales_csv", source, fmt="csv")
    platform.define_pipeline(SALES_PIPELINE)
    result = platform.run_pipeline("commercial-sales-daily",
                                   partition="as_of_date=2026-12-03")
    print(f"pipeline : {result['pipeline']} ({result['status']})")
    print(f"ingested : {result['rows_ingested']} rows")
    print(f"written  : {result['rows_written']} rows to silver/commercial_sales")
    print(f"quarantined: {result['rows_quarantined']} rows")

    # ---- Data Lifecycle Management over the silver dataset -------------
    stewards = Stewardship()
    stewards.assign("commercial_sales", "a.chen")
    audit = AuditLog()
    control = ChangeControl(stewards, audit)

    policy = RetentionPolicy("commercial_sales", retain_days=2555,
                             archive_after_days=365)
    audit.record("a.chen", "retention_policy_set", "commercial_sales",
                 "retain 2555d, archive after 365d")
    print(f"retention: 400-day-old partition -> "
          f"{retention_action(policy, 400)}")
    print(f"retention: 3000-day-old partition -> "
          f"{retention_action(policy, 3000)}")

    control.propose("CHG-101", "commercial_sales",
                    "Add channel column (direct / distributor)", "b.lee")
    try:
        control.approve("CHG-101", "b.lee")
    except ValueError as exc:
        print(f"approval : non-steward approval refused ({exc})")
    control.approve("CHG-101", "a.chen")
    control.apply("CHG-101", "b.lee")
    print("change   : CHG-101 proposed, approved by steward a.chen, applied")

    report = lifecycle_report([policy], stewards, control,
                              {"commercial_sales": 400})
    print(f"lifecycle: {report['datasets'][0]}")
    print("audit log:")
    for entry in audit.entries("commercial_sales"):
        print(f"  #{entry.seq} {entry.timestamp} {entry.actor} "
              f"{entry.action} {entry.detail}")
    print(f"lake dir : {workdir}")


if __name__ == "__main__":
    main()
