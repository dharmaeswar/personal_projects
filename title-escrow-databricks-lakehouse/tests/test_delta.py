"""Delta Lake simulation: MERGE + SCD2, schema evolution, time travel, CDF."""
from __future__ import annotations

import pandas as pd

from title_lakehouse.delta import DeltaTable


def test_scd2_counts(run):
    s = run["summary"]["silver"]
    assert s["dim_title_order_rows"] == 74
    assert s["dim_title_order_current_rows"] == 65
    assert s["schema_evolution_new_column"] is True
    assert "wire_fraud_hold_flag" in s["dim_title_order_columns"]


def test_deleted_order_is_not_current(run):
    from title_lakehouse.delta import DeltaTable
    dim = DeltaTable(run["out"] / "silver" / "dim_title_order")
    current = dim.read()
    cur = current[current["_is_current"] == 1]
    assert "T-10011" not in set(cur["order_id"])  # the day-2 delete
    hist = current[current["order_id"] == "T-10011"]
    assert len(hist) == 1 and int(hist.iloc[0]["_is_current"]) == 0


def test_time_travel(run):
    dim = DeltaTable(run["out"] / "silver" / "dim_title_order")
    v0 = dim.read(version=0)
    assert len(v0) == 60
    v1 = dim.read(version=1)
    assert len(v1) == 69
    v2 = dim.read(version=2)
    assert len(v2) == 74
    with __import__("pytest").raises(ValueError):
        dim.read(version=99)


def test_change_data_feed(run):
    dim = DeltaTable(run["out"] / "silver" / "dim_title_order")
    # New orders inserted by the day-2 CDC appear in the v0 -> v1 feed.
    cdf = dim.changes(0, 1)
    assert set(cdf["order_id"]) >= {"T-10100", "T-10101", "T-10102", "T-10103"}


def test_optimize_keeps_time_travel(run):
    dim = DeltaTable(run["out"] / "silver" / "dim_title_order")
    before = len(dim.history())
    res = dim.optimize(zorder_by="parcel_id")
    assert len(dim.history()) == before + 1
    assert dim.read(version=0) is not None
    assert len(dim.read()) == 74
    assert res["zorder_by"] == "parcel_id"


def test_merge_upsert_plain(tmp_path):
    t = DeltaTable(tmp_path / "t")
    t.append(pd.DataFrame({"id": [1, 2], "v": ["a", "b"]}))
    changes = pd.DataFrame({"id": [2, 3], "v": ["B", "c"],
                            "_change_type": ["update", "insert"]})
    t.merge(changes, key="id")
    df = t.read()
    assert df.set_index("id").loc[2, "v"] == "B"
    assert len(df) == 3
