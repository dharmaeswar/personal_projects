"""Demo: one operations shift on a synthetic retail data platform.

Seeds three pipelines (store sales extract, loyalty events, inventory
snapshot) with run history, lands two batches, triages three alerts,
applies one safe automated remediation, and prints a shift digest.
Run:  python run_demo.py
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

import pandas as pd

from data_platform_operations import (
    PipelineRun,
    alert_digest,
    check_batch,
    pipeline_health,
    remediate,
    sla_breaches,
    triage,
)

random.seed(42)
NOW = datetime(2026, 11, 29, 8, 0)


def seed_runs() -> list[PipelineRun]:
    runs: list[PipelineRun] = []
    specs = [
        ("store_sales_extract", 45, [("succeeded", 38), ("succeeded", 41), ("failed", 12)]),
        ("loyalty_events_stream", 30, [("succeeded", 22), ("succeeded", 25), ("succeeded", 29)]),
        ("inventory_snapshot", 120, [("succeeded", 95), ("succeeded", 132), ("succeeded", 110)]),
    ]
    for pipeline, sla, history in specs:
        for i, (status, minutes) in enumerate(history):
            start = NOW - timedelta(hours=len(history) - i, minutes=minutes)
            runs.append(
                PipelineRun(
                    pipeline=pipeline,
                    run_id=f"{pipeline}-{i+1}",
                    started_at=start,
                    finished_at=start + timedelta(minutes=minutes),
                    status=status,
                    rows_processed=random.randint(50_000, 400_000),
                    sla_minutes=sla,
                )
            )
    return runs


def seed_batch() -> pd.DataFrame:
    rows = 1_000
    return pd.DataFrame(
        {
            "sale_id": [f"S{i:05d}" for i in range(rows)],
            "store_id": [random.randint(1, 120) for _ in range(rows)],
            "amount": [round(random.uniform(2.5, 180.0), 2) for _ in range(rows)],
            "sale_ts": pd.date_range("2026-11-29 06:00", periods=rows, freq="1min"),
        }
    )


def main() -> None:
    runs = seed_runs()
    by_pipeline: dict[str, list[PipelineRun]] = {}
    for run in runs:
        by_pipeline.setdefault(run.pipeline, []).append(run)
    health = {name: pipeline_health(rs) for name, rs in by_pipeline.items()}

    print("== Pipeline health ==")
    for name, h in health.items():
        print(f"{name}: {h['status']} "
              f"(runs {h['runs']}, failures {h['failures']}, "
              f"SLA breaches {h['sla_breaches']}, "
              f"success rate {h['success_rate']})")
    for breach in sla_breaches(runs):
        print(f"SLA breach: {breach.pipeline} run {breach.run_id} "
              f"took {breach.duration_minutes:.0f} min (SLA {breach.sla_minutes})")

    print("\n== Batch quality ==")
    batch = check_batch(
        "store_sales-20261129-0600", "store_sales", seed_batch(),
        key_columns=["sale_id"], expected_min_rows=500,
        newest_timestamp=datetime(2026, 11, 29, 7, 40), now=NOW,
        max_latency_minutes=60,
    )
    print(f"batch {batch.batch_id}: passed={batch.passed} quarantined={batch.quarantined}")
    for finding in batch.findings:
        print(f"  {finding}")

    stale = check_batch(
        "inventory-20261128-2200", "inventory_snapshot",
        seed_batch().head(40),
        key_columns=["sale_id"], expected_min_rows=500,
        newest_timestamp=datetime(2026, 11, 28, 22, 0), now=NOW,
        max_latency_minutes=60,
    )
    print(f"batch {stale.batch_id}: passed={stale.passed} quarantined={stale.quarantined}")
    for finding in stale.findings:
        print(f"  {finding}")

    print("\n== Incident triage ==")
    incidents = [
        triage("INC-101", "Store sales extract failed overnight", "alert",
               affected_pipeline="store_sales_extract",
               customers_affected=False, data_stale=True,
               retry_succeeded=False, business_hours=True),
        triage("INC-102", "Loyalty events latency above SLA", "alert",
               affected_pipeline="loyalty_events_stream",
               customers_affected=False, data_stale=True,
               retry_succeeded=False, business_hours=True),
        triage("INC-103", "Inventory snapshot slow but completed", "ticket",
               affected_pipeline="inventory_snapshot",
               customers_affected=False, data_stale=False,
               retry_succeeded=True, business_hours=False),
    ]
    for inc in incidents:
        print(f"[{inc.severity}] {inc.incident_id}: {inc.title} "
              f"-> runbook {inc.runbook or 'none'}, escalated={inc.escalated}")

    print("\n== Automation ==")
    failed = next(r for r in runs if r.status == "failed")
    print(remediate(failed, incidents[0]))

    print("\n" + alert_digest(incidents, health))


if __name__ == "__main__":
    main()
