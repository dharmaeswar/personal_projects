"""Tests for the monthly business-performance readout and the quarterly
board summary. Seeded values come from the shared fixture warehouse:
revenue 2026-10 $60,000.00, 2026-11 $67,083.33; open pipeline $489,000;
win rate 2/3; coverage 1.63x; avg deal $156,375; cycle 72.3 days.
"""
from gtm_analytics.readout import (board_summary, monthly_readout,
                                   render_board_text, render_readout_text)


def test_monthly_readout_values(conn):
    r = monthly_readout(conn)
    assert r["period"] == "2026-11"
    assert r["prior_period"] == "2026-10"
    assert r["recognised_revenue_usd"] == 67083.33
    assert r["prior_revenue_usd"] == 60000.0
    # (67083.33 - 60000) / 60000 = 11.8%
    assert r["revenue_mom_change_pct"] == 11.8
    assert r["open_pipeline_usd"] == 489000.0
    assert r["win_rate"] == 0.6667
    assert r["pipeline_coverage_vs_quota"] == 1.63
    assert r["avg_deal_size_usd"] == 156375.0
    assert r["avg_sales_cycle_days"] == 72.3


def test_monthly_readout_narrative_names_the_numbers(conn):
    r = monthly_readout(conn)
    text = " ".join(r["narrative"])
    assert "2026-11" in text and "$67,083.33" in text
    assert "up 11.8%" in text
    assert "$489,000.00" in text and "1.63x" in text
    assert r["top_segment"] in text
    assert r["top_segment_pipeline_usd"] > 0


def test_readout_metric_definitions_come_from_registry(conn):
    r = monthly_readout(conn)
    assert "open_pipeline_usd" in r["metric_definitions"]
    assert "amount_usd" in r["metric_definitions"]["open_pipeline_usd"]
    assert "Closed Won" in r["metric_definitions"]["open_pipeline_usd"]


def test_board_summary_totals(conn):
    s = board_summary(conn)
    assert s["periods"] == ["2026-10", "2026-11"]
    assert s["total_recognised_revenue_usd"] == 127083.33
    assert s["open_pipeline_usd"] == 489000.0
    assert s["win_rate"] == 0.6667
    assert "$127,083.33" in s["headline"]


def test_rendered_texts_are_complete(conn):
    readout_text = render_readout_text(monthly_readout(conn))
    assert readout_text.startswith("MONTHLY BUSINESS PERFORMANCE READOUT")
    assert "Metric definitions" in readout_text
    board_text = render_board_text(board_summary(conn))
    assert board_text.startswith("QUARTERLY BOARD SUMMARY")
    assert "2026-10" in board_text and "2026-11" in board_text
