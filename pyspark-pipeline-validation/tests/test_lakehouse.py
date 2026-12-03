"""Tests for the medallion lakehouse ingest (bronze -> silver -> gold).

Deterministic data: 120 base transactions, then 20 inserts, 10 updates and
3 stale updates in the day-2 incremental.
"""
import json
from pathlib import Path

import pandas as pd

from spark_pipeline.lakehouse import (
    build_gold,
    generate_landing_batches,
    merge_into_silver,
    reconcile_lakehouse,
    run_lakehouse,
    storage_summary,
)


def test_landing_batches_have_expected_sizes():
    batch1, batch2 = generate_landing_batches()
    assert len(batch1) == 120
    assert len(batch2) == 33  # 20 inserts + 10 updates + 3 stale
    assert batch1["txn_id"].is_unique


def test_first_merge_inserts_everything():
    batch1, _ = generate_landing_batches()
    silver, stats = merge_into_silver(None, batch1)
    assert len(silver) == 120
    assert stats == {"inserted": 120, "updated": 0, "stale_ignored": 0}


def test_incremental_merge_counts():
    batch1, batch2 = generate_landing_batches()
    silver, _ = merge_into_silver(None, batch1)
    silver, stats = merge_into_silver(silver, batch2)
    assert stats == {"inserted": 20, "updated": 10, "stale_ignored": 3}
    assert len(silver) == 140
    assert silver["txn_id"].is_unique


def test_update_applies_amount_correction_and_status_flip():
    batch1, batch2 = generate_landing_batches()
    silver, _ = merge_into_silver(None, batch1)
    before = silver.set_index("txn_id")
    silver, _ = merge_into_silver(silver, batch2)
    after = silver.set_index("txn_id")
    # TXN-000005 is the first amount-correction target (k=0 -> 5 + 0*11).
    assert after.loc["TXN-000005", "amount"] == round(before.loc["TXN-000005", "amount"] * 1.10, 2)
    # TXN-000060 is a status-flip target (k=5 -> 5 + 5*11): RETURNED, negated.
    assert after.loc["TXN-000060", "status"] == "RETURNED"
    assert after.loc["TXN-000060", "amount"] == -abs(before.loc["TXN-000060", "amount"])


def test_stale_update_is_ignored():
    batch1, batch2 = generate_landing_batches()
    silver, _ = merge_into_silver(None, batch1)
    silver, _ = merge_into_silver(silver, batch2)
    after = silver.set_index("txn_id")
    # TXN-000002 was a stale-update target carrying amount 999999.99.
    assert after.loc["TXN-000002", "amount"] != 999999.99
    assert (silver["amount"] == 999999.99).sum() == 0


def test_gold_reconciles_to_silver():
    batch1, batch2 = generate_landing_batches()
    silver, _ = merge_into_silver(None, batch1)
    silver, _ = merge_into_silver(silver, batch2)
    gold = build_gold(silver)
    assert len(gold) == 24  # 6 txn_dates x 4 txn_types
    assert reconcile_lakehouse(silver, gold)


def test_run_lakehouse_writes_tables_and_manifest(tmp_path):
    summary = run_lakehouse(tmp_path)
    tables = Path(tmp_path) / "lakehouse_tables"
    assert (tables / "bronze.parquet").exists()
    assert (tables / "silver.parquet").exists()
    assert (tables / "gold.parquet").exists()
    assert summary["bronze_rows"] == 153
    assert summary["silver_rows"] == 140
    assert summary["partitions"] == 6
    assert summary["reconciliation_passed"] is True
    manifest = json.loads((tables / "job_manifest.json").read_text())
    assert manifest["job_name"] == "lakehouse-medallion-ingest"
    assert [t["task_key"] for t in manifest["tasks"]] == [
        "bronze_ingest",
        "silver_merge",
        "gold_build",
    ]


def test_storage_summary_measures_written_tables(tmp_path):
    summary = run_lakehouse(tmp_path)
    tables = Path(tmp_path) / "lakehouse_tables"
    storage = storage_summary(tables)
    assert storage["bronze_bytes"] > 0
    assert storage["silver_bytes"] > 0
    assert storage["gold_bytes"] > 0
    # Gold holds 24 aggregate rows; it must be smaller than silver (140 rows).
    assert storage["gold_bytes"] < storage["silver_bytes"]
    assert storage["total_bytes"] == (
        storage["bronze_bytes"]
        + storage["silver_bytes"]
        + storage["silver_partitioned_bytes"]
        + storage["gold_bytes"]
    )
    assert summary["storage"] == storage


def test_storage_summary_missing_layers_are_skipped(tmp_path):
    assert storage_summary(tmp_path) == {"total_bytes": 0}
