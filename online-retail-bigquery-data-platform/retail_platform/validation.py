"""Data validation: the JD asks Data Engineers to "create new data
validation methods and data analysis tools" and to defend data integrity
on an automated basis. These assertions run after every load and are
recorded, not just printed.
"""
import json
import sqlite3
from datetime import datetime


def run_assertions(conn):
    """Run the assertion suite. Returns a list of {name, status, detail}."""
    checks = []

    def check(name, query, expect):
        got = conn.execute(query).fetchone()[0]
        status = "PASS" if got == expect else "FAIL"
        checks.append({"name": name, "status": status,
                       "expected": expect, "got": got})

    # Uniqueness: silver order keys are unique.
    check("silver_orders order_id unique",
          "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM silver_orders", 0)
    # Referential integrity: every silver order has a known customer/product.
    check("silver_orders orphan customers",
          """SELECT COUNT(*) FROM silver_orders o
             WHERE o.customer_id NOT IN (SELECT customer_id FROM bronze_customers)""", 0)
    check("silver_orders orphan products",
          """SELECT COUNT(*) FROM silver_orders o
             WHERE o.product_id NOT IN (SELECT product_id FROM bronze_products)""", 0)
    # Ranges: no negative totals, no zero-quantity orders in silver.
    check("silver_orders negative totals",
          "SELECT COUNT(*) FROM silver_orders WHERE order_total <= 0", 0)
    check("silver_orders zero quantity",
          "SELECT COUNT(*) FROM silver_orders WHERE quantity <= 0", 0)
    # Completeness: every silver order has a date, channel and category.
    check("silver_orders missing order_date",
          "SELECT COUNT(*) FROM silver_orders WHERE order_date IS NULL OR order_date = ''", 0)
    check("silver_orders missing category",
          "SELECT COUNT(*) FROM silver_orders WHERE category IS NULL OR category = ''", 0)
    # Reconciliation: gold revenue ties back to silver completed orders.
    check("gold revenue reconciles to silver",
          """SELECT ABS((SELECT COALESCE(SUM(revenue), 0) FROM agg_daily_revenue)
                      - (SELECT COALESCE(SUM(order_total), 0) FROM silver_orders
                         WHERE status = 'completed')) < 0.01""", 1)
    # Freshness: newest order is within 2 days of the newest click event.
    max_order = conn.execute("SELECT MAX(order_ts) FROM silver_orders").fetchone()[0]
    max_click = conn.execute("SELECT MAX(event_ts) FROM silver_clicks").fetchone()[0]
    gap_hours = (datetime.fromisoformat(max_click)
                 - datetime.fromisoformat(max_order)).total_seconds() / 3600
    checks.append({"name": "freshness: orders within 2 days of latest click",
                   "status": "PASS" if abs(gap_hours) <= 48 else "FAIL",
                   "expected": "<=48h gap", "got": f"{gap_hours:.1f}h"})
    # Quarantine is non-empty when bad source rows exist (defects are caught).
    q = conn.execute("SELECT COUNT(*) FROM quarantine_orders").fetchone()[0]
    checks.append({"name": "quarantine caught bad orders",
                   "status": "PASS" if q > 0 else "FAIL",
                   "expected": ">0", "got": q})
    return checks


def write_report(conn, out_path):
    checks = run_assertions(conn)
    report = {
        "checks": checks,
        "passed": sum(1 for c in checks if c["status"] == "PASS"),
        "failed": sum(1 for c in checks if c["status"] == "FAIL"),
        "quarantine_orders": conn.execute(
            "SELECT reason, COUNT(*) FROM quarantine_orders GROUP BY reason").fetchall(),
        "quarantine_clicks": conn.execute(
            "SELECT reason, COUNT(*) FROM quarantine_clicks GROUP BY reason").fetchall(),
        "late_clicks": conn.execute("SELECT COUNT(*) FROM late_clicks").fetchone()[0],
    }
    with open(out_path, "w") as f:
        json.dump(report, f, indent=2)
    return report
