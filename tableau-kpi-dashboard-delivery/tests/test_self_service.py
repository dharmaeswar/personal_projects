import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tableau_delivery import self_service

ROWS = [{"product_line": "Medical", "paid": 50000.0, "avg_pmpm": 410.0}]

def test_export_csvs_write_headers_and_rows(tmp_path):
    out = self_service.export_csvs({"kpi_by_product": ROWS}, str(tmp_path))
    assert len(out) == 1
    with open(out[0]) as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["product_line"] == "Medical"

def test_dashboard_html_contains_kpi_values(tmp_path):
    path = str(tmp_path / "dashboard.html")
    self_service.render_dashboard_html({"KPI by Product": ROWS}, path)
    html = open(path).read()
    assert "Medical" in html and "50000.0" in html

def test_stakeholder_summary_names_top_line_and_variance(tmp_path):
    by_product = [{"product_line": "Medical", "paid": 50000.0,
                   "avg_pmpm": 410.0, "denial_rate": 0.08}]
    trend = [{"month": "2026-05", "pmpm": 400.0, "mom_pct": None},
             {"month": "2026-10", "pmpm": 410.0, "mom_pct": 2.5}]
    variance = [{"product_line": "Pharmacy", "pmpm": 120.0,
                 "target_pmpm": 95.0, "variance_pct": 26.32}]
    path = str(tmp_path / "summary.txt")
    text = self_service.stakeholder_summary(by_product, [], trend, variance, path)
    assert "Medical" in text and "Pharmacy" in text
    assert "26.32% above" in text
    assert open(path).read() == text + "\n"
