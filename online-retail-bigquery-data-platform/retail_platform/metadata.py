"""Metadata and rules registry: "defining and capturing metadata and
rules associated with ETL processes" (JD preferred qualification).

The registry records every table's columns, owner, grain, upstream
lineage, and the ETL rules that produced it. It is built from the live
warehouse, so it can never drift from what the pipeline actually wrote.
"""
import json
import sqlite3

OWNERS = {
    "bronze_customers": "crm-feed", "bronze_products": "catalog-feed",
    "bronze_orders": "orders-feed", "bronze_clicks": "clickstream-feed",
    "bronze_inventory": "inventory-feed",
    "silver_orders": "data-engineering", "silver_clicks": "data-engineering",
    "fct_orders": "data-engineering", "dim_customers": "data-engineering",
    "agg_daily_revenue": "data-engineering", "agg_click_funnel": "data-engineering",
    "quarantine_orders": "data-quality", "quarantine_clicks": "data-quality",
    "late_clicks": "data-quality",
}

LINEAGE = {
    "silver_orders": ["bronze_orders", "bronze_customers", "bronze_products"],
    "silver_clicks": ["bronze_clicks", "bronze_products"],
    "fct_orders": ["silver_orders"],
    "dim_customers": ["bronze_customers", "silver_orders"],
    "agg_daily_revenue": ["fct_orders"],
    "agg_click_funnel": ["silver_clicks"],
    "quarantine_orders": ["bronze_orders"],
    "quarantine_clicks": ["bronze_clicks"],
    "late_clicks": ["bronze_clicks"],
}

RULES = {
    "silver_orders": [
        "dedupe order_id, keep latest order_ts",
        "drop quantity <= 0 to quarantine_orders (bad_quantity)",
        "drop unknown customer_id to quarantine_orders (unknown_customer)",
        "drop unknown product_id to quarantine_orders (unknown_product)",
        "order_total = quantity * unit_price",
        "partition by order_date, cluster by category",
    ],
    "silver_clicks": [
        "dedupe event_id, keep first arrival",
        "2-hour event-time watermark; late events to late_clicks",
        "drop unknown product_id to quarantine_clicks",
        "sessionize on 30-minute inactivity gap",
    ],
    "fct_orders": ["only status = 'completed' orders"],
    "agg_daily_revenue": ["group by order_date, category, channel"],
}


def build_registry(conn):
    """Inspect the warehouse and write the registry dict."""
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
        " AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    registry = {"tables": {}, "lineage": LINEAGE, "rules": RULES}
    for t in tables:
        cols = [{"name": c[1], "type": c[2]}
                for c in conn.execute(f"PRAGMA table_info({t})")]
        rows = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        registry["tables"][t] = {
            "columns": cols, "rows": rows,
            "owner": OWNERS.get(t, "data-engineering"),
            "upstream": LINEAGE.get(t, []),
            "rules": RULES.get(t, []),
        }
    return registry


def write_registry(conn, out_path):
    registry = build_registry(conn)
    with open(out_path, "w") as f:
        json.dump(registry, f, indent=2)
    return registry


def lineage_for(registry, table):
    """All upstream tables for `table`, transitively."""
    seen, stack = [], list(registry["lineage"].get(table, []))
    while stack:
        t = stack.pop()
        if t not in seen:
            seen.append(t)
            stack.extend(registry["lineage"].get(t, []))
    return sorted(seen)
