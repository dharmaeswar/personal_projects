"""Data-quality checks: every load is checked before marts rebuild.

A failed check is recorded with the rule that caught it; the load
does not silently ship bad numbers to a dashboard.
"""
from __future__ import annotations

CHECKS = [
    ("orphan_opportunity", "opportunity whose account_id has no dim_account row",
     "SELECT COUNT(*) FROM stg_opportunity o LEFT JOIN dim_account a "
     "ON a.account_id = o.account_id AND a.is_current = 1 WHERE a.account_id IS NULL"),
    ("negative_amount", "opportunity or invoice with amount_usd < 0",
     "SELECT (SELECT COUNT(*) FROM stg_opportunity WHERE amount_usd < 0) + "
     "(SELECT COUNT(*) FROM stg_invoice WHERE amount_usd < 0)"),
    ("duplicate_opportunity", "duplicate opportunity_id in staging",
     "SELECT COUNT(*) - COUNT(DISTINCT opportunity_id) FROM stg_opportunity"),
    ("missing_close_date", "open opportunity with no close_date",
     "SELECT COUNT(*) FROM stg_opportunity WHERE stage NOT IN ('Closed Won', 'Closed Lost') "
     "AND (close_date IS NULL OR close_date = '')"),
    ("orphan_usage_event", "usage event whose account_id has no dim_account row",
     "SELECT COUNT(*) FROM stg_usage_event e LEFT JOIN dim_account a "
     "ON a.account_id = e.account_id AND a.is_current = 1 WHERE a.account_id IS NULL"),
    ("revenue_reconcile", "mart_revenue total differs from paid-invoice total for a period",
     "SELECT COUNT(*) FROM (SELECT mr.period FROM mart_revenue mr "
     "JOIN (SELECT period, SUM(amount_usd) AS paid_total FROM stg_invoice "
     "WHERE status = 'paid' GROUP BY period) p ON p.period = mr.period "
     "WHERE ABS(mr.total_amount_usd - p.paid_total) > 0.01)"),
]


def run_all_checks(conn):
    """Return a list of {check, description, failures} dicts."""
    results = []
    for name, description, sql in CHECKS:
        count = conn.execute(sql).fetchone()[0]
        results.append({"check": name, "description": description,
                        "failures": int(count),
                        "passed": int(count) == 0})
    return results


def all_passed(checks):
    return all(c["passed"] for c in checks)
