"""Operational store (Lakebase-style) + governance (Unity Catalog-style)."""
from __future__ import annotations

from title_lakehouse import serving as svc


def test_serving_sync_row_count(run):
    assert run["summary"]["serving"]["rows_synced"] == 65


def test_lookup_returns_masked_pii(run):
    row, secs = svc.lookup(run["out"] / "serving.db", "T-10001")
    assert row is not None
    assert secs < 1.0
    # Borrower name is masked; SSN last-4 is a hash, never the raw value.
    assert "***" in row["borrower_name"]
    assert row["borrower_ssn_last4"].startswith("hash:")
    assert len(row["borrower_ssn_last4"]) == 17


def test_lookup_missing_returns_none(run):
    row, _ = svc.lookup(run["out"] / "serving.db", "T-99999")
    assert row is None


def test_point_in_time_restore(run):
    from title_lakehouse.delta import DeltaTable
    dim = DeltaTable(run["out"] / "silver" / "dim_title_order")
    v0 = dim.read(version=0)
    v0_current = v0[v0["_is_current"] == 1]
    res = svc.restore_as_of(v0_current, run["out"] / "serving_restore.db")
    assert res["rows_synced"] == 60
    row, _ = svc.lookup(run["out"] / "serving_restore.db", "T-10011")
    assert row is not None  # T-10011 existed at v0, deleted only in v1


def test_lineage_logged(run):
    assert run["summary"]["lineage_entries"] == 2
