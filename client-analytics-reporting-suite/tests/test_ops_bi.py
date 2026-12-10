import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from client_analytics.ops_bi import (
    DAX_CATALOGUE, DATABRICKS_VIEWS, kpis, run, seed_orders,
    tableau_workbook_spec, validate_orders, validate_workbook,
)


def test_planted_defects_quarantined():
    valid, quarantined = validate_orders(seed_orders())
    assert len(valid) == 480
    assert len(quarantined) == 4
    reasons = {why for _, why in quarantined}
    assert reasons == {"duplicate order_id", "negative or missing revenue",
                       "unknown region", "invalid month"}


def test_kpis_reconcile_python_vs_sql():
    valid, _ = validate_orders(seed_orders())
    result = kpis(valid)
    assert result["sql_mismatches"] == 0
    assert result["order_count"] == 480
    assert abs(sum(v["share_pct"] for v in result["by_region"].values()) - 100.0) < 0.1
    assert abs(sum(v["revenue"] for v in result["by_region"].values())
               - result["total_revenue"]) < 0.05


def test_dax_catalogue_and_databricks_views():
    assert len(DAX_CATALOGUE) == 6
    assert all("fact_orders" in d or "dim_" in d or "[" in d for _, d in DAX_CATALOGUE)
    assert set(DATABRICKS_VIEWS) == {"vw_ops_revenue_by_region_month",
                                     "vw_ops_revenue_by_product_line"}
    assert all(v.startswith("CREATE OR REPLACE VIEW") for v in DATABRICKS_VIEWS.values())


def test_tableau_workbook_spec_valid_and_catches_errors():
    assert validate_workbook(tableau_workbook_spec()) == []
    bad = tableau_workbook_spec()
    bad["sheets"][0]["measures"] = ["Nope"]
    bad["dashboards"][0]["sheets"] = ["Missing Sheet"]
    assert len(validate_workbook(bad)) == 2


def test_run_exports_excel_csvs(tmp_path):
    out = run(out_dir=str(tmp_path))
    assert out["valid"] == 480 and out["quarantined"] == 4
    assert out["workbook_errors"] == []
    assert set(out["files"]) == {"ops_kpi_by_region.csv", "ops_kpi_by_month.csv",
                                 "ops_dax_catalogue.csv", "ops_exceptions.csv"}
    for name in out["files"]:
        assert (tmp_path / name).read_text().strip()
