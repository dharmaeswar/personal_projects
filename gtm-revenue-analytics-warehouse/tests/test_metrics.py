"""Metric tests: every registry metric computes the right number."""
from gtm_analytics.metrics import METRICS, compute_metrics, get_metric


def test_registry_has_all_jd_metrics():
    for name in ("open_pipeline_usd", "win_rate", "avg_deal_size_usd",
                 "monthly_recurring_revenue_usd", "pipeline_coverage",
                 "avg_sales_cycle_days", "tokens_per_account"):
        assert name in METRICS


def test_unknown_metric_raises():
    try:
        get_metric("made_up_metric")
    except KeyError as e:
        assert "made_up_metric" in str(e)
    else:
        raise AssertionError("expected KeyError")


def test_open_pipeline_and_win_rate(conn):
    m = compute_metrics(conn)
    assert m["open_pipeline_usd"] == 489000.0
    # 2 won / (2 won + 1 lost)
    assert m["win_rate"] == 0.6667
    assert m["avg_deal_size_usd"] == 156375.0


def test_revenue_and_coverage(conn):
    m = compute_metrics(conn)
    assert m["monthly_recurring_revenue_usd"] == {"2026-10": 60000.0, "2026-11": 67083.33}
    # 489000 / 300000 quota
    assert m["pipeline_coverage"] == 1.63


def test_sales_cycle_days(conn):
    m = compute_metrics(conn)
    # Closed Won: OPP-2001 73d, OPP-2004 78d; Closed Lost: OPP-2006 66d
    # mean = (73 + 78 + 66) / 3 = 72.333 -> 72.3
    assert m["avg_sales_cycle_days"] == 72.3


def test_tokens_per_account(conn):
    m = compute_metrics(conn)
    assert m["tokens_per_account"] == {"ACC-1001": 2650000, "ACC-1003": 3170000,
                                       "ACC-1002": 410000, "ACC-1005": 680000}
