"""Tests for the Iceberg-style open table format module (synthetic data)."""

import pytest

from lakehouse.iceberg import (
    Catalog, CommitConflict, Field, IcebergTable, PartitionField,
    Schema, SchemaError,
)


def make_table(tmp_path):
    schema = Schema(0, [
        Field(1, "order_id", "long", required=True),
        Field(2, "region", "string", required=True),
        Field(3, "amount", "double"),
        Field(4, "ordered_at", "string"),
    ])
    return IcebergTable(tmp_path / "orders", "analytics.orders", schema,
                        [PartitionField("region"),
                         PartitionField("ordered_at", "day")])


def rows():
    return [
        {"order_id": 1, "region": "us-east", "amount": 10.0,
         "ordered_at": "2026-12-01T09:00:00"},
        {"order_id": 2, "region": "us-east", "amount": 20.0,
         "ordered_at": "2026-12-01T10:00:00"},
        {"order_id": 3, "region": "us-west", "amount": 99.0,
         "ordered_at": "2026-12-02T09:00:00"},
    ]


def test_metadata_shape(tmp_path):
    t = make_table(tmp_path)
    meta = t.metadata
    assert meta["format-version"] == 2
    assert meta["current-snapshot-id"] is None
    assert meta["refs"]["main"]["type"] == "branch"
    assert meta["last-column-id"] == 4


def test_append_and_scan(tmp_path):
    t = make_table(tmp_path)
    snap = t.append(rows())
    assert t.current_snapshot_id == snap
    assert len(t.scan()) == 3
    summary = t.snapshots()[-1]["summary"]
    assert summary["total-records"] == 3
    assert summary["total-data-files"] == 2  # two partitions


def test_hidden_partitioning_day_transform(tmp_path):
    t = make_table(tmp_path)
    t.append(rows())
    parts = {tuple(sorted(f.partition.items()))
             for f in t.plan_scan().files}
    assert (("ordered_at_day", "2026-12-01"),
            ("region", "us-east")) in parts


def test_partition_pruning(tmp_path):
    t = make_table(tmp_path)
    t.append(rows())
    plan = t.plan_scan({"region": ("eq", "us-west")})
    assert plan.files_scanned == 1
    assert plan.files_pruned_by_partition == 1
    assert [r["order_id"] for r in t.scan({"region": ("eq", "us-west")})] == [3]


def test_bounds_pruning(tmp_path):
    t = make_table(tmp_path)
    t.append(rows())
    plan = t.plan_scan({"amount": ("gt", 50.0)})
    assert plan.files_pruned_by_bounds == 1  # us-east max is 20
    assert [r["order_id"] for r in t.scan({"amount": ("gt", 50.0)})] == [3]


def test_time_travel(tmp_path):
    t = make_table(tmp_path)
    s1 = t.append(rows())
    t.append([{"order_id": 4, "region": "us-east", "amount": 5.0,
               "ordered_at": "2026-12-03T09:00:00"}])
    assert len(t.scan(snapshot_id=s1)) == 3
    assert len(t.scan()) == 4


def test_schema_evolution_add_column_keeps_history(tmp_path):
    t = make_table(tmp_path)
    s1 = t.append(rows())
    schema = t.add_column("channel", "string")
    assert schema.fields[-1].id == 5  # new field ID allocated
    assert t.metadata["current-schema-id"] == 1
    assert len(t.scan(snapshot_id=s1)) == 3  # old files still readable
    t.append([{"order_id": 9, "region": "us-east", "amount": 1.0,
               "ordered_at": "2026-12-04T09:00:00", "channel": "web"}])
    assert t.scan({"order_id": ("eq", 9)})[0]["channel"] == "web"


def test_rename_column_keeps_field_id(tmp_path):
    t = make_table(tmp_path)
    schema = t.rename_column("amount", "order_amount")
    renamed = schema.field("order_amount")
    assert renamed.id == 3


def test_schema_validation_rejects_bad_rows(tmp_path):
    t = make_table(tmp_path)
    with pytest.raises(SchemaError):
        t.append([{"order_id": None, "region": "us-east"}])
    with pytest.raises(SchemaError):
        t.append([{"order_id": 1, "region": "us-east", "nope": 1}])
    with pytest.raises(SchemaError):
        t.append([{"order_id": "x", "region": "us-east"}])
    with pytest.raises(SchemaError):
        t.append([])


def test_optimistic_concurrency_conflict(tmp_path):
    t = make_table(tmp_path)
    s1 = t.append(rows())
    t.append([{"order_id": 4, "region": "us-west", "amount": 1.0,
               "ordered_at": "2026-12-02T10:00:00"}],
             expected_snapshot_id=s1)
    with pytest.raises(CommitConflict):
        t.append([{"order_id": 5, "region": "us-west", "amount": 1.0,
                   "ordered_at": "2026-12-02T11:00:00"}],
                 expected_snapshot_id=s1)  # stale base


def test_overwrite_partition(tmp_path):
    t = make_table(tmp_path)
    t.append(rows())
    t.overwrite_partition(
        {"region": "us-east", "ordered_at_day": "2026-12-01"},
        [{"order_id": 10, "region": "us-east", "amount": 7.0,
          "ordered_at": "2026-12-01T12:00:00"}])
    ids = sorted(r["order_id"] for r in t.scan())
    assert ids == [3, 10]


def test_delete_where_copy_on_write(tmp_path):
    t = make_table(tmp_path)
    t.append(rows())
    t.delete_where("order_id", 2)
    assert sorted(r["order_id"] for r in t.scan()) == [1, 3]
    assert t.snapshots()[-1]["operation"] == "delete"


def test_expire_snapshots_reports_orphans(tmp_path):
    t = make_table(tmp_path)
    t.append(rows())
    t.overwrite_partition(
        {"region": "us-east", "ordered_at_day": "2026-12-01"},
        [{"order_id": 10, "region": "us-east", "amount": 7.0,
          "ordered_at": "2026-12-01T12:00:00"}])
    t.append([{"order_id": 11, "region": "us-west", "amount": 1.0,
               "ordered_at": "2026-12-05T09:00:00"}])
    result = t.expire_snapshots(retain_last=1)
    assert len(result["expired-snapshots"]) == 2
    assert len(result["orphan-files"]) == 1  # replaced us-east file
    assert len(t.snapshots()) == 1
    assert len(t.scan()) == 3


def test_rollback(tmp_path):
    t = make_table(tmp_path)
    s1 = t.append(rows())
    t.append([{"order_id": 4, "region": "us-east", "amount": 5.0,
               "ordered_at": "2026-12-03T09:00:00"}])
    t.rollback(s1)
    assert t.current_snapshot_id == s1
    assert len(t.scan()) == 3
    with pytest.raises(KeyError):
        t.rollback(999999)


def test_reopen_table_from_metadata(tmp_path):
    t = make_table(tmp_path)
    snap = t.append(rows())
    reopened = make_table(tmp_path)  # metadata.json already exists
    assert reopened.current_snapshot_id == snap
    assert len(reopened.scan()) == 3


def test_catalog_governance_listing(tmp_path):
    t = make_table(tmp_path)
    t.append(rows())
    catalog = Catalog()
    catalog.register(t)
    listing = catalog.list_tables()
    assert listing[0]["name"] == "analytics.orders"
    assert listing[0]["owner"] == "data-platform"
    assert listing[0]["retention-days"] == 90
    with pytest.raises(KeyError):
        catalog.register(t)
