import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tableau_delivery import workbook

def _spec():
    by_product = [{"product_line": "Medical", "claims": 100, "paid": 50000.0,
                   "avg_pmpm": 410.0, "denial_rate": 0.08, "mom_pmpm_pct": 2.1}]
    trend = [{"month": "2026-10", "pmpm": 410.0, "mom_pct": 2.1}]
    return workbook.build_workbook(by_product, [], trend)

def test_valid_workbook_passes():
    assert workbook.validate_workbook(_spec()) == []

def test_workbook_has_five_sheets_two_dashboards():
    spec = _spec()
    assert len(spec["sheets"]) == 5
    assert len(spec["dashboards"]) == 2
    assert len(spec["calculated_fields"]) == 4

def test_unknown_measure_fails():
    spec = _spec()
    spec["sheets"][0]["measures"] = ["Not A Field"]
    errs = workbook.validate_workbook(spec)
    assert any("unknown measure" in e for e in errs)

def test_sheet_without_measures_fails():
    spec = _spec()
    spec["sheets"][1]["measures"] = []
    errs = workbook.validate_workbook(spec)
    assert any("no measures" in e for e in errs)

def test_filter_on_unknown_field_fails():
    spec = _spec()
    spec["sheets"][0]["filters"] = [{"field": "nope", "values": ["x"]}]
    errs = workbook.validate_workbook(spec)
    assert any("unknown field" in e for e in errs)

def test_dashboard_referencing_missing_sheet_fails():
    spec = _spec()
    spec["dashboards"][0]["sheets"].append("Missing Sheet")
    errs = workbook.validate_workbook(spec)
    assert any("missing sheet" in e for e in errs)
