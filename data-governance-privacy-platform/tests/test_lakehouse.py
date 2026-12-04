"""Tests for the lakehouse-governance module."""

from __future__ import annotations

import json

import pytest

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
from run_lakehouse import build_demo


def _table(name="orders", legal_hold=False):
    return LakehouseTable(
        name=name,
        namespace="retail",
        table_format="iceberg",
        owner_team="data-governance",
        partition_columns=["order_date"],
        columns=[
            Column("order_id", "string", INTERNAL),
            Column("customer_email", "string", CONFIDENTIAL),
            Column("payment_card", "string", RESTRICTED),
            Column("qty", "int", INTERNAL),
            Column("order_date", "string", INTERNAL),
        ],
        legal_hold=legal_hold,
    )


def _file(partition, rows=4, mib=64, n=0):
    return DataFile(
        path=f"s3://lakehouse/orders/part-{n:04d}.parquet",
        partition=dict(partition),
        row_count=rows,
        size_bytes=mib * 1024 * 1024,
        snapshot_id=0,
    )


def _catalog_with_snapshot():
    catalog = LakehouseCatalog()
    table = _table()
    catalog.register(table)
    table.commit_snapshot(
        engine="spark",
        files=[_file({"order_date": "2026-12-01"}, n=0),
               _file({"order_date": "2026-12-02"}, n=1)],
        rows_added=8, rows_deleted=0, note="initial load",
    )
    return catalog, table


def test_register_rejects_unknown_format():
    catalog = LakehouseCatalog()
    table = _table()
    table.table_format = "parquet"
    with pytest.raises(ValueError, match="unknown format"):
        catalog.register(table)


def test_register_rejects_duplicate_table():
    catalog = LakehouseCatalog()
    catalog.register(_table())
    with pytest.raises(ValueError, match="already registered"):
        catalog.register(_table())


def test_register_rejects_unknown_partition_column():
    catalog = LakehouseCatalog()
    table = _table()
    table.partition_columns = ["no_such_column"]
    with pytest.raises(ValueError, match="partition column"):
        catalog.register(table)


def test_snapshot_lineage_links_parent():
    _, table = _catalog_with_snapshot()
    second = table.commit_snapshot(
        engine="trino", files=[_file({"order_date": "2026-12-03"}, n=2)],
        rows_added=4, rows_deleted=0, note="increment")
    assert second.snapshot_id == 2
    assert second.parent_id == 1
    assert table.current_snapshot is second


def test_schema_evolution_adds_column():
    _, table = _catalog_with_snapshot()
    table.evolve_schema(add_columns=[Column("loyalty_tier", "string", INTERNAL)])
    assert "loyalty_tier" in table.column_names()
    assert table.schema_history == ["added column loyalty_tier (string)"]


def test_schema_evolution_rejects_duplicate_column():
    _, table = _catalog_with_snapshot()
    with pytest.raises(ValueError, match="already exists"):
        table.evolve_schema(add_columns=[Column("qty", "int", INTERNAL)])


def test_schema_evolution_allows_int_to_bigint():
    _, table = _catalog_with_snapshot()
    table.evolve_schema(widen={"qty": "bigint"})
    assert table.column("qty").dtype == "bigint"


def test_schema_evolution_rejects_narrowing():
    _, table = _catalog_with_snapshot()
    with pytest.raises(ValueError, match="cannot change"):
        table.evolve_schema(widen={"qty": "string"})


def test_time_travel_reads_old_snapshot():
    _, table = _catalog_with_snapshot()
    table.commit_snapshot(
        engine="trino", files=[_file({"order_date": "2026-12-03"}, n=2)],
        rows_added=4, rows_deleted=0)
    snap1 = table.read_snapshot(1)
    assert len(snap1.files) == 2
    assert snap1.note == "initial load"
    with pytest.raises(KeyError):
        table.read_snapshot(99)


def test_partition_pruning_skips_other_partitions():
    _, table = _catalog_with_snapshot()
    kept = table.files_for_partition({"order_date": "2026-12-02"})
    assert len(kept) == 1
    assert kept[0].partition == {"order_date": "2026-12-02"}


def test_scan_denies_restricted_column_for_analyst():
    catalog, _ = _catalog_with_snapshot()
    result = GovernedScanner(catalog).scan(
        "analyst", "reporting", "orders", ["order_id", "payment_card"])
    assert result.allowed is False
    assert "may not read" in result.reason
    assert result.rows_returned == 0


def test_scan_masks_confidential_column_for_auditor():
    catalog, _ = _catalog_with_snapshot()
    result = GovernedScanner(catalog).scan(
        "auditor", "audit", "orders", ["customer_email", "order_id"])
    assert result.allowed is True
    assert result.masked is True
    assert result.rows_returned == 8
    masked = result.rows[0]["customer_email"]
    assert masked != "customer_email_r0"
    assert masked.startswith("***")


def test_scan_allows_privileged_role_unmasked():
    catalog, _ = _catalog_with_snapshot()
    result = GovernedScanner(catalog).scan(
        "data-engineer", "reporting", "orders", ["payment_card", "qty"])
    assert result.allowed is True
    assert result.masked is False
    assert result.rows[0]["payment_card"] == "payment_card_r0"


def test_scan_blocks_model_training_on_held_table():
    catalog = LakehouseCatalog()
    table = _table(legal_hold=True)
    catalog.register(table)
    table.commit_snapshot(engine="spark", files=[_file({"order_date": "2026-12-01"})],
                          rows_added=4, rows_deleted=0)
    result = GovernedScanner(catalog).scan(
        "data-engineer", "model-training", "orders", ["qty"])
    assert result.allowed is False
    assert "legal hold" in result.reason


def test_scan_reports_pruning_and_cost():
    catalog, _ = _catalog_with_snapshot()
    result = GovernedScanner(catalog).scan(
        "analyst", "reporting", "orders", ["order_id"],
        engine="trino", partition_filter={"order_date": "2026-12-01"})
    assert result.files_scanned == 1
    assert result.files_pruned == 1
    assert result.data_scanned_gib == 0.0625
    assert result.cost_usd == pytest.approx(0.000313, abs=1e-6)


def test_cost_tracker_totals_and_breakdown():
    tracker = CostTracker()
    tracker.record("trino", "orders", 1.0)
    tracker.record("spark", "payments", 2.0)
    tracker.record("trino", "orders", 0.5)
    assert tracker.total_scanned_gib() == 3.5
    assert tracker.total_cost() == pytest.approx(0.005 * 1.5 + 0.004 * 2.0)
    assert tracker.cost_by_table() == {"orders": pytest.approx(0.0075),
                                       "payments": pytest.approx(0.008)}
    assert tracker.cost_by_engine()["trino"] == pytest.approx(0.0075)


def test_compaction_recommendation_flags_small_files():
    catalog = LakehouseCatalog()
    table = LakehouseTable(
        name="events", namespace="streaming", table_format="delta",
        owner_team="data-platform", partition_columns=["event_date"],
        columns=[Column("event_id", "string", INTERNAL),
                 Column("event_date", "string", INTERNAL)])
    catalog.register(table)
    table.commit_snapshot(
        engine="flink",
        files=[_file({"event_date": "2026-12-04"}, rows=2, mib=2, n=i)
               for i in range(60)],
        rows_added=120, rows_deleted=0)
    recommendation = compaction_recommendation(table)
    assert recommendation is not None
    assert "60 files" in recommendation
    assert "2.0 MiB" in recommendation


def test_compaction_recommendation_ignores_healthy_table():
    _, table = _catalog_with_snapshot()
    assert compaction_recommendation(table) is None


def test_compact_merges_files_and_preserves_rows():
    catalog = LakehouseCatalog()
    table = LakehouseTable(
        name="events", namespace="streaming", table_format="delta",
        owner_team="data-platform", partition_columns=["event_date"],
        columns=[Column("event_id", "string", INTERNAL),
                 Column("event_date", "string", INTERNAL)])
    catalog.register(table)
    table.commit_snapshot(
        engine="flink",
        files=[_file({"event_date": "2026-12-04"}, rows=2, mib=2, n=i)
               for i in range(60)],
        rows_added=120, rows_deleted=0)
    snap = compact(table)
    assert len(table.current_snapshot.files) == 1
    assert sum(f.row_count for f in table.current_snapshot.files) == 120
    assert "60 files -> 1 files" in snap.note
    assert snap.parent_id == 1


def test_demo_report_is_deterministic():
    first = json.dumps(build_demo(), sort_keys=True)
    second = json.dumps(build_demo(), sort_keys=True)
    assert first == second


def test_demo_counts():
    report = build_demo()
    assert report["tables"] == ["orders", "payments", "shopper_events"]
    assert report["orders_snapshots"] == 2
    assert report["orders_schema_history"] == ["added column loyalty_tier (string)"]
    assert report["time_travel_snapshot_1_files"] == 3
    scans = report["scans"]
    assert scans["analyst_orders_pruned"]["files_scanned"] == 1
    assert scans["analyst_orders_pruned"]["files_pruned"] == 3
    assert scans["analyst_orders_restricted"]["allowed"] is False
    assert scans["auditor_orders_masked"]["masked"] is True
    assert scans["auditor_orders_masked"]["rows_returned"] == 20
    assert scans["training_on_hold"]["allowed"] is False
    assert scans["streaming_events"]["rows_returned"] == 120
    assert report["compaction_files_before"] == 60
    assert report["compaction_files_after"] == 1
    assert report["total_scanned_gib"] == 0.617188
    assert report["total_cost_usd"] == pytest.approx(0.003016, abs=1e-6)
