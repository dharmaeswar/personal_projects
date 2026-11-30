"""Tests for multi-cloud shortcuts, mirroring and catalog federation."""

from __future__ import annotations

import pytest

from lakehouse.shortcuts import (
    MetadataCache,
    ShortcutError,
    authorize_shortcut,
    check_access,
    convert_table_format,
    federate_table,
    mirror_table,
    register_shortcut,
    render_shortcut_report,
    resolve_shortcut,
    sync_metadata,
)


# --- Shortcuts -----------------------------------------------------------

def test_register_shortcut_records_pointer_not_copy():
    registry = {}
    rec = register_shortcut(registry, name="sales-s3", provider="aws",
                            source_path="s3://bucket/sales",
                            target_table="sales", table_format="delta")
    assert rec["copied"] is False
    assert registry["sales-s3"]["provider"] == "aws"
    assert resolve_shortcut(registry, "sales-s3")["target_table"] == "sales"


def test_register_shortcut_rejects_unknown_provider():
    with pytest.raises(ShortcutError, match="unsupported provider"):
        register_shortcut({}, name="x", provider="oracle",
                          source_path="s3://b/p", target_table="t")


def test_register_shortcut_rejects_unknown_format():
    with pytest.raises(ShortcutError, match="unsupported table format"):
        register_shortcut({}, name="x", provider="aws",
                          source_path="s3://b/p", target_table="t",
                          table_format="avro")


def test_register_shortcut_rejects_duplicate_name():
    registry = {}
    register_shortcut(registry, name="x", provider="aws",
                      source_path="s3://b/p", target_table="t")
    with pytest.raises(ShortcutError, match="already exists"):
        register_shortcut(registry, name="x", provider="gcp",
                          source_path="gs://b/p", target_table="t2")


def test_register_shortcut_rejects_empty_path():
    with pytest.raises(ShortcutError, match="non-empty"):
        register_shortcut({}, name="x", provider="aws",
                          source_path="", target_table="t")


# --- Mirroring -----------------------------------------------------------

def test_mirror_first_run_marks_changed():
    state = mirror_table([{"id": 1}, {"id": 2}], source_name="orders")
    assert state["rows"] == 2
    assert state["changed"] is True
    assert len(state["checksum"]) == 16


def test_mirror_unchanged_source_reports_not_changed():
    rows = [{"id": 1}, {"id": 2}]
    first = mirror_table(rows)
    second = mirror_table(rows, previous=first)
    assert second["changed"] is False
    assert second["checksum"] == first["checksum"]


def test_mirror_changed_source_detected():
    first = mirror_table([{"id": 1}])
    second = mirror_table([{"id": 1}, {"id": 2}], previous=first)
    assert second["changed"] is True
    assert second["rows"] == 2


# --- Catalog federation + metadata sync ----------------------------------

def test_federate_and_sync_in_sync():
    catalog = {}
    entry = federate_table(catalog, external_catalog="databricks-uc",
                           table="orders", columns=["id", "amount"],
                           schema_version=3, table_format="delta")
    report = sync_metadata(entry, ["id", "amount"], 3)
    assert report["in_sync"] is True
    assert report["added"] == [] and report["removed"] == []
    assert report["version_gap"] == 0


def test_sync_metadata_reports_added_and_removed_columns():
    catalog = {}
    entry = federate_table(catalog, external_catalog="glue",
                           table="events", columns=["id", "ts", "old_col"],
                           schema_version=1)
    report = sync_metadata(entry, ["id", "ts", "new_col"], 2)
    assert report["in_sync"] is False
    assert report["added"] == ["new_col"]
    assert report["removed"] == ["old_col"]
    assert report["version_gap"] == 1


def test_federate_rejects_duplicate_table():
    catalog = {}
    federate_table(catalog, external_catalog="c", table="t",
                   columns=["id"], schema_version=1)
    with pytest.raises(ShortcutError, match="already federated"):
        federate_table(catalog, external_catalog="c", table="t",
                       columns=["id"], schema_version=1)


# --- Format interop ------------------------------------------------------

def test_convert_delta_to_iceberg_maps_version_to_snapshot():
    desc = {"table": "orders", "format": "delta", "schema": ["id", "amount"],
            "partition_columns": ["dt"], "location": "abfss://c@a.dfs/orders",
            "version": 7}
    out = convert_table_format(desc, "iceberg")
    assert out["format"] == "iceberg"
    assert out["snapshot_id"] == 7
    assert out["schema"] == ["id", "amount"]
    assert out["partition_columns"] == ["dt"]


def test_convert_iceberg_to_delta_maps_snapshot_to_version():
    desc = {"table": "orders", "format": "iceberg", "schema": ["id"],
            "partition_columns": [], "location": "s3://b/orders",
            "snapshot_id": 42}
    out = convert_table_format(desc, "delta")
    assert out["format"] == "delta"
    assert out["version"] == 42


def test_convert_same_format_returns_copy():
    desc = {"table": "t", "format": "delta", "schema": ["id"],
            "location": "x", "version": 1}
    out = convert_table_format(desc, "delta")
    assert out == desc and out is not desc


def test_convert_from_parquet_rejected():
    desc = {"table": "t", "format": "parquet", "schema": ["id"],
            "location": "x"}
    with pytest.raises(ShortcutError, match="no table metadata"):
        convert_table_format(desc, "delta")


# --- Metadata cache ------------------------------------------------------

def test_metadata_cache_hit_and_expiry():
    now = [1000.0]
    cache = MetadataCache(ttl_seconds=60.0, time_fn=lambda: now[0])
    cache.put("orders", {"version": 3})
    assert cache.get("orders") == {"version": 3}
    now[0] = 1061.0  # past the 60s TTL
    assert cache.get("orders") is None


def test_metadata_cache_invalidate():
    cache = MetadataCache(ttl_seconds=300.0)
    cache.put("t", {"v": 1})
    cache.invalidate("t")
    assert cache.get("t") is None


# --- Security model ------------------------------------------------------

def test_check_access_allows_listed_operation_only():
    grants = {"alice": {"orders": ["read", "write"]}, "bob": {"orders": ["read"]}}
    assert check_access(grants, principal="alice", operation="write",
                        resource="orders") is True
    assert check_access(grants, principal="bob", operation="write",
                        resource="orders") is False
    assert check_access(grants, principal="mallory", operation="read",
                        resource="orders") is False


def test_authorize_shortcut_uses_target_table():
    grants = {"alice": {"orders": ["read"]}}
    shortcut = {"name": "s", "target_table": "orders"}
    assert authorize_shortcut(grants, principal="alice",
                              shortcut=shortcut) is True
    assert authorize_shortcut(grants, principal="bob",
                              shortcut=shortcut) is False


# --- Reporting -----------------------------------------------------------

def test_render_shortcut_report_lists_shortcuts():
    registry = {}
    register_shortcut(registry, name="a", provider="azure",
                      source_path="abfss://c@a.dfs/sales",
                      target_table="sales")
    register_shortcut(registry, name="b", provider="aws",
                      source_path="s3://bucket/events",
                      target_table="events", table_format="iceberg")
    lines = render_shortcut_report(registry)
    assert lines[0] == "2 shortcut(s) registered, no data copied:"
    assert any("azure" in line and "sales" in line for line in lines)
    assert any("iceberg" in line for line in lines)
