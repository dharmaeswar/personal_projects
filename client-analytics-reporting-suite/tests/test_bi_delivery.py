import os

import pytest

from client_analytics.bi_delivery import (
    databricks_views, excel_vba_macro, powerbi_measures, reconcile,
    write_delivery_pack)
from client_analytics.bi_measures import compute_measures


def _measures():
    monthly = [
        {"month": "2026-05", "txn_count": 2, "volume": 300.0,
         "avg_ticket": 150.0, "active_accounts": 2,
         "volume_change_pct": None},
        {"month": "2026-06", "txn_count": 1, "volume": 100.0,
         "avg_ticket": 100.0, "active_accounts": 1,
         "volume_change_pct": -66.67},
    ]
    channels = [
        {"channel": "web", "txn_count": 2, "volume": 250.0,
         "avg_ticket": 125.0},
        {"channel": "branch", "txn_count": 1, "volume": 150.0,
         "avg_ticket": 150.0},
    ]
    return compute_measures(monthly, channels)


def test_databricks_views_shape():
    sql = databricks_views()
    assert "CREATE OR REPLACE VIEW analytics.gold.vw_kpi_by_month" in sql
    assert "CREATE OR REPLACE VIEW analytics.gold.vw_kpi_by_channel" in sql
    assert "FROM analytics.gold.fact_transactions" in sql
    assert sql.count("WHERE is_valid") == 2
    assert "share_of_total_pct" in sql and "running_total" in sql


def test_databricks_views_rejects_unsafe_identifiers():
    with pytest.raises(ValueError):
        databricks_views(catalog="a; DROP TABLE x")
    with pytest.raises(ValueError):
        databricks_views(schema="gold--")


def test_powerbi_measures_cover_catalogue():
    measures = _measures()
    dax = powerbi_measures(measures["catalogue"])
    for row in measures["catalogue"]:
        assert row["dax_style"] in dax
        assert row["definition"] in dax
    assert dax.count("=") >= len(measures["catalogue"])


def test_excel_vba_macro():
    bas = excel_vba_macro()
    assert 'Attribute VB_Name = "KpiRefresh"' in bas
    assert "qt.Refresh BackgroundQuery:=False" in bas
    assert "Last refreshed" in bas
    with pytest.raises(ValueError):
        excel_vba_macro(sheet='x" & Evil')
    with pytest.raises(ValueError):
        excel_vba_macro(max_stale_hours=0)


def test_reconcile_and_mismatch():
    totals = reconcile(_measures())
    assert totals == {"month_total": 400.0, "channel_total": 400.0,
                      "total_txns": 3}
    bad = _measures()
    bad["channels"][0]["volume"] += 1
    with pytest.raises(ValueError):
        reconcile(bad)


def test_write_delivery_pack(tmp_path):
    result = write_delivery_pack(_measures(), str(tmp_path))
    assert result["files"] == ["databricks_views.sql",
                                "excel_refresh.bas",
                                "powerbi_measures.dax"]
    for name in result["files"]:
        assert os.path.getsize(tmp_path / name) > 0
    # A mismatched pack writes nothing.
    bad = _measures()
    bad["total_volume"] = 999.0
    with pytest.raises(ValueError):
        write_delivery_pack(bad, str(tmp_path / "bad"))
    assert not (tmp_path / "bad").exists()
