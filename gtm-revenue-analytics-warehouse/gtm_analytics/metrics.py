"""Governed metrics: one source of truth for every GTM number.

A metric exists only in this registry (name, plain-language
definition, formula, owner, grain, source tables). Dashboards and
ad-hoc analyses read the same definition, so two reports can never
disagree about what a number means.
"""
from __future__ import annotations

METRICS = {
    "open_pipeline_usd": {
        "definition": "Sum of amount_usd over opportunities whose stage is not Closed Won or Closed Lost.",
        "formula": "SUM(amount_usd) WHERE is_open = 1",
        "owner": "Revenue Operations", "grain": "opportunity", "source": "fact_pipeline",
    },
    "win_rate": {
        "definition": "Closed Won opportunities divided by all closed opportunities (Won + Lost).",
        "formula": "SUM(is_won) / (SUM(is_won) + SUM(is_lost)) over closed opportunities",
        "owner": "Revenue Operations", "grain": "opportunity", "source": "fact_pipeline",
    },
    "avg_deal_size_usd": {
        "definition": "Mean amount_usd over all opportunities.",
        "formula": "AVG(amount_usd)",
        "owner": "Revenue Operations", "grain": "opportunity", "source": "fact_pipeline",
    },
    "monthly_recurring_revenue_usd": {
        "definition": "Sum of paid invoice amounts in a period, i.e. recognised revenue for that month.",
        "formula": "SUM(amount_usd) over paid invoices by period",
        "owner": "Finance", "grain": "account-month", "source": "fact_revenue",
    },
    "pipeline_coverage": {
        "definition": "Open pipeline divided by the quarterly quota target. Above 3.0x is healthy.",
        "formula": "open_pipeline_usd / quota_target_usd",
        "owner": "Revenue Operations", "grain": "quarter", "source": "fact_pipeline",
    },
    "avg_sales_cycle_days": {
        "definition": "Mean days from created_date to close_date over closed opportunities.",
        "formula": "AVG(close_date - created_date) WHERE stage IN ('Closed Won', 'Closed Lost')",
        "owner": "Revenue Operations", "grain": "opportunity", "source": "dim_opportunity",
    },
    "tokens_per_account": {
        "definition": "Total product-usage tokens per account in the loaded window.",
        "formula": "SUM(tokens) GROUP BY account",
        "owner": "Product Analytics", "grain": "account-day", "source": "fact_product_usage",
    },
}


def get_metric(name):
    if name not in METRICS:
        raise KeyError(f"unknown metric: {name!r} — add it to the registry first")
    return METRICS[name]


def compute_metrics(conn, quota_target_usd=300000.0):
    """Compute every registry metric from the warehouse. Returns a dict
    of metric name -> value."""
    cur = conn.cursor()
    open_pipeline = cur.execute(
        "SELECT COALESCE(SUM(amount_usd), 0) FROM fact_pipeline WHERE is_open = 1"
    ).fetchone()[0]
    won, lost = cur.execute(
        "SELECT COALESCE(SUM(is_won), 0), COALESCE(SUM(is_lost), 0) FROM fact_pipeline"
    ).fetchone()
    avg_deal = cur.execute(
        "SELECT AVG(amount_usd) FROM fact_pipeline").fetchone()[0]
    revenue = {p: a for p, a in cur.execute(
        "SELECT period, total_amount_usd FROM mart_revenue ORDER BY period")}
    cycle = cur.execute(
        "SELECT AVG(julianday(close_date) - julianday(created_date)) "
        "FROM dim_opportunity WHERE is_current = 1 "
        "AND stage IN ('Closed Won', 'Closed Lost')").fetchone()[0]
    tokens = {a: t for a, t in cur.execute(
        "SELECT account_id, SUM(total_tokens) FROM mart_product_usage GROUP BY account_id")}
    closed = won + lost
    return {
        "open_pipeline_usd": round(open_pipeline, 2),
        "win_rate": round(won / closed, 4) if closed else None,
        "avg_deal_size_usd": round(avg_deal, 2) if avg_deal is not None else None,
        "monthly_recurring_revenue_usd": {k: round(v, 2) for k, v in revenue.items()},
        "pipeline_coverage": round(open_pipeline / quota_target_usd, 2),
        "avg_sales_cycle_days": round(cycle, 1) if cycle is not None else None,
        "tokens_per_account": tokens,
    }
