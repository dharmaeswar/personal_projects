"""Monthly business-performance readout and quarterly board summary.

This is the document the Business Analytics team hands leadership: a
monthly readout built only from the governed metric registry and the
marts, so every number in the narrative traces to one metric
definition and the dashboards can never disagree with the text.

- monthly_readout: latest month vs prior month — recognised revenue,
  month-over-month change, open pipeline, win rate, coverage vs quota,
  average deal size, average sales cycle, and the strongest segment.
- board_summary: quarter roll-up — total recognised revenue, open
  pipeline, win rate, coverage, and a one-paragraph headline.
"""
from __future__ import annotations

from .dashboards import finance_revenue_summary, gtm_pipeline_dashboard
from .metrics import get_metric


def _pct_change(current, prior):
    if prior in (None, 0):
        return None
    return round((current - prior) / prior * 100, 1)


def monthly_readout(conn, quota_target_usd=300000.0):
    """Build the monthly business-performance readout from the warehouse.

    Returns a dict with the latest period, the prior period, the
    registry metrics for the month, and plain-language narrative lines.
    Raises ValueError when fewer than two revenue periods exist,
    because a month-over-month readout needs a prior month to compare.
    """
    revenue = finance_revenue_summary(conn)
    if len(revenue) < 2:
        raise ValueError("monthly readout needs at least two revenue periods")
    latest, prior = revenue[-1], revenue[-2]
    dashboard = gtm_pipeline_dashboard(conn, quota_target_usd)
    mom = _pct_change(latest["total_amount_usd"], prior["total_amount_usd"])
    top_segment = max(dashboard["by_segment"],
                      key=lambda s: s["total_amount_usd"])
    direction = "up" if mom is not None and mom >= 0 else "down"
    readout = {
        "period": latest["period"],
        "prior_period": prior["period"],
        "recognised_revenue_usd": latest["total_amount_usd"],
        "prior_revenue_usd": prior["total_amount_usd"],
        "revenue_mom_change_pct": mom,
        "open_pipeline_usd": dashboard["open_pipeline_usd"],
        "win_rate": dashboard["win_rate"],
        "pipeline_coverage_vs_quota": dashboard["pipeline_coverage_vs_quota"],
        "avg_deal_size_usd": dashboard["avg_deal_size_usd"],
        "avg_sales_cycle_days": dashboard["avg_sales_cycle_days"],
        "top_segment": top_segment["segment"],
        "top_segment_pipeline_usd": top_segment["total_amount_usd"],
        "metric_definitions": {
            name: get_metric(name)["definition"]
            for name in ("open_pipeline_usd", "win_rate",
                         "monthly_recurring_revenue_usd", "pipeline_coverage")
        },
    }
    readout["narrative"] = [
        f"Recognised revenue in {latest['period']} was "
        f"${latest['total_amount_usd']:,.2f}, {direction} {abs(mom)}% "
        f"month over month from ${prior['total_amount_usd']:,.2f} "
        f"in {prior['period']}.",
        f"Open pipeline stands at ${dashboard['open_pipeline_usd']:,.2f}, "
        f"{dashboard['pipeline_coverage_vs_quota']}x the quarterly quota, "
        f"with a {dashboard['win_rate']:.0%} win rate on closed deals.",
        f"Average deal size is ${dashboard['avg_deal_size_usd']:,.2f} and the "
        f"average sales cycle is {dashboard['avg_sales_cycle_days']} days.",
        f"The strongest segment is {top_segment['segment']} at "
        f"${top_segment['total_amount_usd']:,.2f} of open pipeline.",
    ]
    return readout


def board_summary(conn, quota_target_usd=300000.0):
    """Quarterly board summary: total recognised revenue, pipeline, win
    rate and coverage, plus a headline paragraph. Built from the same
    registry metrics as the monthly readout."""
    revenue = finance_revenue_summary(conn)
    dashboard = gtm_pipeline_dashboard(conn, quota_target_usd)
    total_revenue = round(sum(r["total_amount_usd"] for r in revenue), 2)
    periods = [r["period"] for r in revenue]
    summary = {
        "periods": periods,
        "total_recognised_revenue_usd": total_revenue,
        "open_pipeline_usd": dashboard["open_pipeline_usd"],
        "win_rate": dashboard["win_rate"],
        "pipeline_coverage_vs_quota": dashboard["pipeline_coverage_vs_quota"],
        "avg_deal_size_usd": dashboard["avg_deal_size_usd"],
    }
    summary["headline"] = (
        f"Across {periods[0]} to {periods[-1]}, recognised revenue totalled "
        f"${total_revenue:,.2f}. Open pipeline is "
        f"${dashboard['open_pipeline_usd']:,.2f} "
        f"({dashboard['pipeline_coverage_vs_quota']}x quarterly quota) with a "
        f"{dashboard['win_rate']:.0%} win rate and an average deal size of "
        f"${dashboard['avg_deal_size_usd']:,.2f}."
    )
    return summary


def render_readout_text(readout):
    lines = [f"MONTHLY BUSINESS PERFORMANCE READOUT — {readout['period']}",
             f"Prior month: {readout['prior_period']}", ""]
    lines.extend(readout["narrative"])
    lines.append("")
    lines.append("Metric definitions (governed registry):")
    for name, definition in readout["metric_definitions"].items():
        lines.append(f"- {name}: {definition}")
    return "\n".join(lines) + "\n"


def render_board_text(summary):
    lines = ["QUARTERLY BOARD SUMMARY",
             f"Periods covered: {', '.join(summary['periods'])}", "",
             summary["headline"]]
    return "\n".join(lines) + "\n"
