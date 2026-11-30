"""Quality + dashboard tests: checks catch bad loads; dashboards agree
with the metric registry."""
from gtm_analytics.dashboards import (deep_dive_segment, finance_revenue_summary,
                                      gtm_pipeline_dashboard, product_usage_summary)
from gtm_analytics.quality import all_passed, run_all_checks


def test_all_checks_pass_on_clean_load(conn):
    checks = run_all_checks(conn)
    assert all_passed(checks), [c for c in checks if not c["passed"]]


def test_orphan_opportunity_caught(conn):
    conn.execute(
        "INSERT INTO stg_opportunity VALUES ('OPP-9999','ACC-9999','Ghost','Proposal',"
        "1000.0,'2026-11-01','2026-12-01','x.rep','Outbound','salesforce','v3','2026-11-30')")
    conn.commit()
    failed = [c["check"] for c in run_all_checks(conn) if not c["passed"]]
    assert "orphan_opportunity" in failed


def test_negative_amount_caught(conn):
    conn.execute(
        "INSERT INTO stg_invoice VALUES ('INV-9999','ACC-1001','2026-11-01',-50.0,"
        "'paid','2026-11','billing','v2','2026-11-30')")
    conn.commit()
    failed = [c["check"] for c in run_all_checks(conn) if not c["passed"]]
    assert "negative_amount" in failed


def test_gtm_dashboard_agrees_with_metrics(conn):
    d = gtm_pipeline_dashboard(conn)
    assert d["open_pipeline_usd"] == 489000.0
    assert d["win_rate"] == 0.6667
    assert d["pipeline_coverage_vs_quota"] == 1.63
    assert sum(s["opportunity_count"] for s in d["by_stage"]) == 8
    assert sum(s["opportunity_count"] for s in d["by_segment"]) == 8


def test_finance_summary(conn):
    rows = finance_revenue_summary(conn)
    assert rows == [
        {"period": "2026-10", "total_amount_usd": 60000.0, "invoice_count": 2,
         "paying_accounts": 2},
        {"period": "2026-11", "total_amount_usd": 67083.33, "invoice_count": 3,
         "paying_accounts": 3},
    ]


def test_product_summary(conn):
    rows = product_usage_summary(conn)
    assert rows[0]["account_id"] == "ACC-1001"
    assert rows[0]["total_tokens"] == 2650000  # inference across both days
    assert len(rows) == 5


def test_deep_dive_segment(conn):
    d = deep_dive_segment(conn, "Enterprise")
    assert d["opportunity_count"] == 4
    assert d["total_amount_usd"] == 990000.0
    assert d["opportunities"][0]["opportunity_id"] == "OPP-2004"
