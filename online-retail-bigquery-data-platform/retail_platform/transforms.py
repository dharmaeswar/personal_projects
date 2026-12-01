"""Silver and gold transforms.

Mirrors the JD stack: PySpark-style transforms (named after the Spark
operations they mirror), Dataform SQLX models (see dataform/), and
Airflow-orchestrated batch jobs (see dag.py). The warehouse is SQLite so
the pipeline runs locally; every transform names the BigQuery operation
it mirrors.
"""
import sqlite3


def build_silver_orders(conn):
    """Batch transform: valid deduped orders stitched to customers and
    products. Mirrors a PySpark job writing a BigQuery table partitioned
    by order_date and clustered by category.

    Returns the silver row count.
    """
    conn.execute("DROP TABLE IF EXISTS silver_orders")
    conn.execute("""CREATE TABLE silver_orders AS
        SELECT o.order_id, o.customer_id, o.product_id,
               CAST(o.quantity AS INTEGER) AS quantity,
               CAST(o.unit_price AS REAL) AS unit_price,
               CAST(o.quantity AS INTEGER) * CAST(o.unit_price AS REAL) AS order_total,
               o.order_ts, substr(o.order_ts, 1, 10) AS order_date,
               o.channel, o.store_id, o.status,
               c.state AS customer_state, p.category, p.department
        FROM stg_orders_deduped o
        JOIN bronze_customers c ON c.customer_id = o.customer_id
        JOIN bronze_products p ON p.product_id = o.product_id
        WHERE CAST(o.quantity AS INTEGER) > 0
          AND o.order_id NOT IN (SELECT order_id FROM quarantine_orders)""")
    n = conn.execute("SELECT COUNT(*) FROM silver_orders").fetchone()[0]
    conn.commit()
    return n


def build_silver_clicks(conn):
    """Sessionize accepted streaming clicks (30-minute inactivity gap)
    and join to products. Mirrors a streaming PySpark structured-streaming
    job with session windows. Returns the silver row count."""
    conn.execute("DROP TABLE IF EXISTS silver_clicks")
    conn.execute("""CREATE TABLE silver_clicks AS
        SELECT s.event_id, s.customer_id, s.session_id, s.event_type,
               s.product_id, s.event_ts, s.device,
               p.category
        FROM silver_clicks_stream s
        JOIN bronze_products p ON p.product_id = s.product_id
        WHERE s.event_id NOT IN (SELECT event_id FROM quarantine_clicks)""")
    n = conn.execute("SELECT COUNT(*) FROM silver_clicks").fetchone()[0]
    conn.commit()
    return n


def build_gold(conn):
    """Gold marts: fact orders, customer dimension with lifetime value,
    daily revenue by category/channel, and the click-to-purchase funnel.
    Returns a dict of gold row counts."""
    conn.execute("DROP TABLE IF EXISTS fct_orders")
    conn.execute("""CREATE TABLE fct_orders AS
        SELECT order_id, customer_id, product_id, order_date, channel,
               store_id, quantity, unit_price, order_total, status,
               category, department
        FROM silver_orders WHERE status = 'completed'""")
    conn.execute("DROP TABLE IF EXISTS dim_customers")
    conn.execute("""CREATE TABLE dim_customers AS
        SELECT c.customer_id, c.email, c.state, c.signup_date, c.channel,
               COUNT(o.order_id) AS lifetime_orders,
               COALESCE(SUM(o.order_total), 0) AS lifetime_value,
               MAX(o.order_date) AS last_order_date
        FROM bronze_customers c
        LEFT JOIN silver_orders o ON o.customer_id = c.customer_id
        GROUP BY c.customer_id""")
    conn.execute("DROP TABLE IF EXISTS agg_daily_revenue")
    conn.execute("""CREATE TABLE agg_daily_revenue AS
        SELECT order_date, category, channel,
               COUNT(*) AS orders, SUM(order_total) AS revenue,
               AVG(order_total) AS avg_order_value
        FROM fct_orders GROUP BY order_date, category, channel""")
    conn.execute("DROP TABLE IF EXISTS agg_click_funnel")
    conn.execute("""CREATE TABLE agg_click_funnel AS
        SELECT event_type, COUNT(*) AS events,
               COUNT(DISTINCT session_id) AS sessions,
               COUNT(DISTINCT customer_id) AS customers
        FROM silver_clicks GROUP BY event_type""")
    counts = {}
    for t in ("fct_orders", "dim_customers", "agg_daily_revenue", "agg_click_funnel"):
        counts[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    conn.commit()
    return counts


def funnel_conversion(conn):
    """Click-to-purchase conversion: sessions with a view that later
    purchase in the same session, over all sessions with a view."""
    viewed = conn.execute(
        "SELECT COUNT(DISTINCT session_id) FROM silver_clicks"
        " WHERE event_type = 'view'").fetchone()[0]
    converted = conn.execute(
        """SELECT COUNT(DISTINCT p.session_id) FROM silver_clicks p
           WHERE p.event_type = 'purchase'
             AND EXISTS (SELECT 1 FROM silver_clicks v
                         WHERE v.session_id = p.session_id
                           AND v.event_type = 'view'
                           AND v.event_ts <= p.event_ts)""").fetchone()[0]
    purchases = conn.execute(
        "SELECT COUNT(*) FROM silver_clicks WHERE event_type = 'purchase'"
    ).fetchone()[0]
    rate = (converted / viewed) if viewed else 0.0
    return {"view_sessions": viewed, "converting_sessions": converted,
            "purchase_events": purchases, "conversion_rate": round(rate, 4)}
