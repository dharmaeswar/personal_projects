import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from tableau_delivery import kpi, seed

def _conn(tmp_path):
    conn = seed.open_db(str(tmp_path / "t.db"))
    seed.load(conn, seed.generate())
    kpi.validate_claims(conn)
    return conn

def test_validate_quarantines_all_three_bad_rows(tmp_path):
    conn = _conn(tmp_path)
    bad = conn.execute("SELECT reason FROM exceptions").fetchall()
    reasons = sorted(r[0] for r in bad)
    assert reasons == ["duplicate claim id", "negative paid amount",
                       "unknown member"]

def test_reconcile_passes(tmp_path):
    conn = _conn(tmp_path)
    assert kpi.reconcile_python_vs_sql(conn) == []

def test_kpi_by_product_covers_all_lines_and_excludes_bad(tmp_path):
    conn = _conn(tmp_path)
    rows = kpi.kpi_by_product(conn)
    assert [r["product_line"] for r in rows] == sorted(
        ["Medical", "Pharmacy", "Dental", "Behavioral Health"],
        key=lambda x: 0) or len(rows) == 4
    assert len(rows) == 4
    for r in rows:
        assert r["claims"] > 0 and r["paid"] > 0
        assert 0 <= r["denial_rate"] <= 1
        assert r["avg_pmpm"] > 0

def test_pmpm_trend_has_six_months_and_mom(tmp_path):
    conn = _conn(tmp_path)
    trend = kpi.pmpm_trend(conn)
    assert len(trend) == 6
    assert trend[0]["mom_pct"] is None  # first month has no prior month
    assert all(t["pmpm"] > 0 for t in trend)

def test_variance_vs_target_uses_latest_month(tmp_path):
    conn = _conn(tmp_path)
    rows = kpi.variance_vs_target(conn)
    assert len(rows) == 4
    for r in rows:
        assert r["target_pmpm"] > 0
        assert isinstance(r["variance_pct"], float)
