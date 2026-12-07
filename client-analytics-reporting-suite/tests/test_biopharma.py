import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from client_analytics import biopharma, ingest


def fresh_conn(tmp_path):
    conn = ingest.open_db(str(tmp_path / "test.db"))
    dataset = biopharma.generate()
    biopharma.load(conn, dataset)
    return conn, dataset


def test_counts(tmp_path):
    conn, dataset = fresh_conn(tmp_path)
    assert len(dataset["products"]) == 6
    assert len(dataset["hcps"]) == 120
    # 6 products x 6 months x 40 HCPs = 1440 seeded rows + 4 planted faults.
    assert len(dataset["sales"]) == 1444
    assert conn.execute("SELECT COUNT(*) FROM biopharma_products").fetchone()[0] == 6
    assert conn.execute("SELECT COUNT(*) FROM biopharma_hcps").fetchone()[0] == 120
    assert conn.execute("SELECT COUNT(*) FROM biopharma_sales").fetchone()[0] == 1444


def test_generate_is_deterministic():
    assert biopharma.generate() == biopharma.generate()


def test_planted_faults_are_caught(tmp_path):
    conn, _ = fresh_conn(tmp_path)
    valid, exceptions = biopharma.validate_sales(conn)
    checks = sorted(e["check"] for e in exceptions)
    assert "negative_sales" in checks
    assert "missing_sales" in checks
    assert "duplicate_sale_id" in checks
    assert "unknown_product" in checks
    assert len(exceptions) == 4
    assert len(valid) == 1440
    assert all(v["sales"] is not None and v["sales"] >= 0 for v in valid)
    assert len({v["sale_id"] for v in valid}) == len(valid)


def test_reconciliation_matches(tmp_path):
    conn, _ = fresh_conn(tmp_path)
    valid, _ = biopharma.validate_sales(conn)
    assert biopharma.reconcile_python_vs_sql(conn, valid) == []


def test_market_share_sums_to_100(tmp_path):
    conn, dataset = fresh_conn(tmp_path)
    valid, _ = biopharma.validate_sales(conn)
    shares = biopharma.market_share(valid, dataset["products"])
    assert len(shares) == 6
    for area in ("Oncology", "Specialty"):
        area_sum = sum(r["area_share_pct"] for r in shares
                       if r["therapy_area"] == area)
        assert abs(area_sum - 100.0) < 0.05
    assert abs(sum(r["overall_share_pct"] for r in shares) - 100.0) < 0.05
    # Sorted by total sales, highest first.
    totals = [r["total_sales"] for r in shares]
    assert totals == sorted(totals, reverse=True)


def test_growth_math_on_handbuilt_rows():
    rows = [
        {"product_id": "PRD-01", "month": "2026-05", "sales": 100.0},
        {"product_id": "PRD-01", "month": "2026-08", "sales": 150.0},
        {"product_id": "PRD-02", "month": "2026-06", "sales": 200.0},
        {"product_id": "PRD-02", "month": "2026-09", "sales": 100.0},
    ]
    growth = {g["product_id"]: g for g in biopharma.growth_by_product(rows)}
    assert growth["PRD-01"]["growth_pct"] == 50.0
    assert growth["PRD-02"]["growth_pct"] == -50.0


def test_prescriber_targets(tmp_path):
    conn, dataset = fresh_conn(tmp_path)
    valid, _ = biopharma.validate_sales(conn)
    top, summary = biopharma.prescriber_targets(valid, dataset["hcps"])
    assert len(top) == 10
    sales = [t["sales"] for t in top]
    assert sales == sorted(sales, reverse=True)
    assert all(1 <= t["decile"] <= 10 for t in top)
    assert summary["top_decile_hcp_count"] == 24
    assert 0 < summary["top_decile_share_pct"] < 100


def test_exports_write_csvs(tmp_path):
    conn, dataset = fresh_conn(tmp_path)
    valid, exceptions = biopharma.validate_sales(conn)
    shares = biopharma.market_share(valid, dataset["products"])
    growth = biopharma.growth_by_product(valid)
    targets, _ = biopharma.prescriber_targets(valid, dataset["hcps"])
    out_dir = str(tmp_path / "out")
    files = biopharma.export_biopharma(out_dir, shares, growth, targets, exceptions)
    assert files == ["biopharma_market_share.csv", "biopharma_growth.csv",
                     "biopharma_prescriber_targets.csv", "biopharma_exceptions.csv"]
    for f in files:
        assert os.path.exists(os.path.join(out_dir, f))
    with open(os.path.join(out_dir, "biopharma_market_share.csv")) as fh:
        assert fh.readline().strip() == (
            "product_id,name,therapy_area,total_sales,area_share_pct,overall_share_pct")
    with open(os.path.join(out_dir, "biopharma_exceptions.csv")) as fh:
        lines = fh.readlines()
    assert len(lines) == 5  # header + 4 planted faults


def test_summary_section_names_top_product(tmp_path):
    conn, dataset = fresh_conn(tmp_path)
    valid, exceptions = biopharma.validate_sales(conn)
    shares = biopharma.market_share(valid, dataset["products"])
    growth = biopharma.growth_by_product(valid)
    targets, summary = biopharma.prescriber_targets(valid, dataset["hcps"])
    text = biopharma.summary_section(shares, growth, targets, summary,
                                     len(valid), len(dataset["sales"]),
                                     exceptions, [])
    assert shares[0]["product_id"] in text
    assert "1440 valid" in text
    assert "mismatches: 0" in text
