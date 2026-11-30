"""Dashboards: the three reports the JD asks for.

- GTM pipeline dashboard (Revenue Operations): pipeline by stage,
  open pipeline, win rate, coverage vs quota, deep-dive by segment.
- Finance revenue summary: recognised revenue by month.
- Product usage summary: tokens and events by account.
Every number comes from the governed metric registry or the marts,
so a dashboard and an ad-hoc query can never disagree.
"""
from __future__ import annotations

from .metrics import compute_metrics


def gtm_pipeline_dashboard(conn, quota_target_usd=300000.0):
    metrics = compute_metrics(conn, quota_target_usd)
    cur = conn.cursor()
    by_stage = [{"stage": s, "opportunity_count": c, "total_amount_usd": round(t, 2),
                 "avg_amount_usd": round(a, 2)}
                for s, c, t, a in cur.execute(
                    "SELECT stage, opportunity_count, total_amount_usd, avg_amount_usd "
                    "FROM mart_pipeline ORDER BY total_amount_usd DESC")]
    by_segment = [{"segment": s, "opportunity_count": c, "total_amount_usd": round(t, 2)}
                  for s, c, t in cur.execute(
                      "SELECT account_segment, COUNT(*), SUM(amount_usd) "
                      "FROM int_opportunity_enriched GROUP BY account_segment")]
    return {
        "open_pipeline_usd": metrics["open_pipeline_usd"],
        "win_rate": metrics["win_rate"],
        "avg_deal_size_usd": metrics["avg_deal_size_usd"],
        "pipeline_coverage_vs_quota": metrics["pipeline_coverage"],
        "avg_sales_cycle_days": metrics["avg_sales_cycle_days"],
        "by_stage": by_stage,
        "by_segment": by_segment,
    }


def finance_revenue_summary(conn):
    cur = conn.cursor()
    return [{"period": p, "total_amount_usd": round(t, 2),
             "invoice_count": c, "paying_accounts": a}
            for p, t, c, a in cur.execute(
                "SELECT period, total_amount_usd, invoice_count, paying_accounts "
                "FROM mart_revenue ORDER BY period")]


def product_usage_summary(conn):
    cur = conn.cursor()
    return [{"account_id": a, "event_type": e, "total_tokens": t, "event_count": c}
            for a, e, t, c in cur.execute(
                "SELECT account_id, event_type, total_tokens, event_count "
                "FROM mart_product_usage ORDER BY total_tokens DESC")]


def deep_dive_segment(conn, segment):
    """Ad-hoc deep dive: pipeline and usage for one account segment."""
    cur = conn.cursor()
    opps = [{"opportunity_id": o, "account_id": a, "name": n, "stage": s,
             "amount_usd": amt}
            for o, a, n, s, amt in cur.execute(
                "SELECT opportunity_id, account_id, name, stage, amount_usd "
                "FROM int_opportunity_enriched WHERE account_segment = ? "
                "ORDER BY amount_usd DESC", (segment,))]
    total = sum(o["amount_usd"] for o in opps)
    return {"segment": segment, "opportunity_count": len(opps),
            "total_amount_usd": round(total, 2), "opportunities": opps}
