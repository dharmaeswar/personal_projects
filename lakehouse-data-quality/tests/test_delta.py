"""Tests for the Delta Lake patterns (lakehouse.delta)."""

import json

import pandas as pd
import pytest

from lakehouse.delta import (
    DeltaTable,
    OperationalStore,
    build_features,
    load_new_files,
    record_run,
    scd2_apply,
)


def _orders() -> pd.DataFrame:
    return pd.DataFrame({
        "order_id": ["O0001", "O0002", "O0003"],
        "customer_id": ["C0001", "C0001", "C0002"],
        "product_id": ["P001", "P001", "P002"],
        "order_date": pd.to_datetime(["2026-11-01", "2026-11-02", "2026-11-03"]),
        "quantity": [2, 1, 3],
        "unit_price": [10.0, 20.0, 5.0],
        "total_amount": [20.0, 20.0, 15.0],
        "region": ["West", "West", "South"],
    })


def test_create_and_read(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    entry = table.create(_orders())
    assert entry["version"] == 1
    assert table.current_version() == 1
    assert len(table.read()) == 3
    assert table.log()[0]["operation"] == "CREATE"


def test_create_rejects_duplicate_keys(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    dup = pd.concat([_orders(), _orders().head(1)], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        table.create(dup)


def test_merge_updates_and_inserts(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    source = pd.DataFrame({
        "order_id": ["O0001", "O0004"],
        "customer_id": ["C0001", "C0003"],
        "product_id": ["P001", "P003"],
        "order_date": pd.to_datetime(["2026-11-01", "2026-11-04"]),
        "quantity": [5, 1],
        "unit_price": [10.0, 30.0],
        "total_amount": [50.0, 30.0],
        "region": ["West", "Midwest"],
    })
    result = table.merge(source)
    assert result == {"version": 2, "inserted": 1, "updated": 1, "rows": 4}
    current = table.read()
    assert current.loc[current["order_id"] == "O0001", "total_amount"].iloc[0] == 50.0
    assert "O0004" in set(current["order_id"])


def test_merge_rejects_duplicate_source_keys(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    source = pd.concat([_orders().head(1), _orders().head(1)], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        table.merge(source)


def test_merge_schema_adds_column(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    source = _orders().head(1).copy()
    source["fulfillment"] = "ship"
    plain = _orders().head(1).copy()
    plain["fulfillment"] = "ship"
    with pytest.raises(ValueError, match="new columns"):
        table.merge(plain)
    result = table.merge(source, merge_schema=True,
                         new_columns={"fulfillment": "ship"})
    assert result["version"] == 2
    assert table.schema_version() == 2
    assert "fulfillment" in table.read().columns
    assert set(table.read()["fulfillment"]) == {"ship"}


def test_time_travel_reads_old_version(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    source = _orders().head(1).copy()
    source["total_amount"] = 999.0
    table.merge(source)
    assert table.read(version=1).loc[lambda d: d["order_id"] == "O0001",
                                     "total_amount"].iloc[0] == 20.0
    assert table.read(version=2).loc[lambda d: d["order_id"] == "O0001",
                                     "total_amount"].iloc[0] == 999.0
    with pytest.raises(ValueError, match="no snapshot"):
        table.read(version=99)


def test_change_data_feed(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    source = _orders().head(1).copy()
    source["total_amount"] = 999.0
    table.merge(source)
    table.delete(["O0003"])
    cdf = table.read_change_feed(1, 3)
    by_type = cdf["change_type"].value_counts().to_dict()
    assert by_type["insert"] == 3  # initial load
    assert by_type["update_preimage"] == 1
    assert by_type["update_postimage"] == 1
    assert by_type["delete"] == 1
    pre = cdf[(cdf["change_type"] == "update_preimage")]
    assert pre["total_amount"].iloc[0] == 20.0
    post = cdf[(cdf["change_type"] == "update_postimage")]
    assert post["total_amount"].iloc[0] == 999.0
    # A range with no commits is empty, not an error.
    assert table.read_change_feed(99, 100).empty


def test_delete_and_cdf(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    result = table.delete(["O0002"])
    assert result == {"version": 2, "deleted": 1, "rows": 2}
    assert "O0002" not in set(table.read()["order_id"])
    assert table.delete(["O9999"])["deleted"] == 0


def test_evolve_schema(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    result = table.evolve_schema("channel", default="online")
    assert result["schema_version"] == 2
    assert set(table.read()["channel"]) == {"online"}
    with pytest.raises(ValueError, match="already exists"):
        table.evolve_schema("channel")


def test_optimize_and_vacuum(tmp_path):
    table = DeltaTable(tmp_path / "orders", key="order_id")
    table.create(_orders())
    table.merge(_orders().head(1))
    table.optimize()
    assert table.current_version() == 3
    assert len(table.read()) == 3
    assert list(table.read()["order_id"]) == sorted(table.read()["order_id"])
    vacuumed = table.vacuum(retain_versions=1)
    assert vacuumed["snapshots_removed"] == 2
    assert vacuumed["retained_from_version"] == 3
    with pytest.raises(ValueError, match="vacuumed"):
        table.read(version=1)
    assert len(table.read(version=3)) == 3


def test_scd2_insert_update_unchanged():
    dim = pd.DataFrame({
        "dim_sk": [1, 2],
        "customer_id": ["C0001", "C0002"],
        "region": ["West", "South"],
        "valid_from": ["2026-01-01", "2026-01-01"],
        "valid_to": [None, None],
        "is_current": [True, True],
    })
    source = pd.DataFrame({
        "customer_id": ["C0001", "C0002", "C0003"],
        "region": ["West", "Midwest", "South"],
    })
    new_dim, stats = scd2_apply(dim, source, "customer_id", ["region"],
                                "2026-11-29")
    assert stats == {"inserted": 1, "updated": 1, "unchanged": 1}
    assert len(new_dim) == 4
    expired = new_dim[(new_dim["customer_id"] == "C0002")
                      & (~new_dim["is_current"])]
    assert len(expired) == 1
    assert expired["valid_to"].iloc[0] == "2026-11-29"
    current = new_dim[new_dim["is_current"]]
    assert set(current["customer_id"]) == {"C0001", "C0002", "C0003"}
    assert current.loc[current["customer_id"] == "C0002",
                       "region"].iloc[0] == "Midwest"
    # Re-applying the same source is a no-op.
    _, stats2 = scd2_apply(new_dim, source, "customer_id", ["region"],
                           "2026-11-29")
    assert stats2 == {"inserted": 0, "updated": 0, "unchanged": 3}


def test_operational_store_sync_lookup(tmp_path):
    store = OperationalStore(tmp_path / "ops.db")
    synced = store.sync(_orders(), "orders", "order_id",
                        index_columns=["customer_id"])
    assert synced["rows_upserted"] == 3
    assert store.count("orders") == 3
    found = store.lookup("orders", "order_id", "O0002")
    assert found is not None and found["customer_id"] == "C0001"
    assert store.lookup("orders", "order_id", "O9999") is None
    # Re-sync with a changed row upserts instead of duplicating.
    changed = _orders().head(1).copy()
    changed["total_amount"] = 77.0
    store.sync(changed, "orders", "order_id")
    assert store.count("orders") == 3
    assert store.lookup("orders", "order_id", "O0001")["total_amount"] == "77.0"
    store.close()


def test_auto_loader_incremental(tmp_path):
    landing = tmp_path / "landing"
    landing.mkdir()
    first = _orders().head(2)
    first.to_parquet(landing / "a.parquet", index=False)
    second = _orders().tail(1)
    second.to_parquet(landing / "b.parquet", index=False)
    data, report = load_new_files(landing, tmp_path / "checkpoint.json")
    assert report == {"files_read": 2, "rows": 3,
                      "files": ["a.parquet", "b.parquet"]}
    assert len(data) == 3
    _, report2 = load_new_files(landing, tmp_path / "checkpoint.json")
    assert report2["files_read"] == 0 and report2["rows"] == 0
    assert json.loads((tmp_path / "checkpoint.json").read_text())[
        "processed"] == ["a.parquet", "b.parquet"]


def test_build_features():
    features = build_features(_orders(), "2026-11-29")
    assert list(features.columns) == [
        "customer_id", "order_count", "total_spend", "distinct_products",
        "last_order_date", "avg_order_value", "days_since_last_order", "as_of"]
    c1 = features[features["customer_id"] == "C0001"].iloc[0]
    assert c1["order_count"] == 2
    assert c1["total_spend"] == 40.0
    assert c1["avg_order_value"] == 20.0
    assert c1["days_since_last_order"] == 27  # 2026-11-29 minus 2026-11-02


def test_record_run(tmp_path):
    record = record_run(tmp_path / "run.json", "demo",
                        {"a": 1}, {"m": 2.5})
    assert record["run_name"] == "demo"
    assert json.loads((tmp_path / "run.json").read_text())["metrics"] == {"m": 2.5}
