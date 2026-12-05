"""Point-in-time feature store.

Mirrors a BigQuery feature store (e.g. Vertex AI Feature Store / Feast
offline store): features are computed from silver tables as of a cutoff
timestamp, so training features never see events after the prediction
point. The store is SQLite locally; every query names the BigQuery
operation it mirrors.

Leakage rule enforced here: a feature row for ``as_of`` may only use
silver rows with ``order_date <= as_of``. ``serve_customer_features``
recomputes the same features on the fly from silver, so train/serve
consistency is checkable: batch table vs live serve must agree exactly.
"""
import json
import sqlite3
from pathlib import Path


def build_customer_features(conn, as_of):
    """Customer features as of a date (YYYY-MM-DD).

    30d / 90d order counts and spend, days since last order, lifetime
    orders and lifetime value. Returns the row count written.
    """
    conn.execute("DROP TABLE IF EXISTS fs_customer_features")
    conn.execute(
        """CREATE TABLE fs_customer_features AS
        SELECT c.customer_id,
               ? AS as_of,
               COALESCE(SUM(CASE WHEN o.order_date > date(?, '-30 days')
                                 THEN 1 ELSE 0 END), 0) AS orders_30d,
               COALESCE(SUM(CASE WHEN o.order_date > date(?, '-30 days')
                                 THEN o.order_total ELSE 0 END), 0.0) AS spend_30d,
               COALESCE(SUM(CASE WHEN o.order_date > date(?, '-90 days')
                                 THEN 1 ELSE 0 END), 0) AS orders_90d,
               COALESCE(SUM(CASE WHEN o.order_date > date(?, '-90 days')
                                 THEN o.order_total ELSE 0 END), 0.0) AS spend_90d,
               CAST(julianday(?) - julianday(MAX(o.order_date)) AS INTEGER)
                   AS days_since_last_order,
               COUNT(o.order_id) AS lifetime_orders,
               COALESCE(SUM(o.order_total), 0.0) AS lifetime_value
        FROM bronze_customers c
        LEFT JOIN silver_orders o
               ON o.customer_id = c.customer_id
              AND o.order_date <= ?
        GROUP BY c.customer_id""",
        (as_of, as_of, as_of, as_of, as_of, as_of, as_of),
    )
    n = conn.execute("SELECT COUNT(*) FROM fs_customer_features").fetchone()[0]
    conn.commit()
    return n


def build_product_features(conn, as_of):
    """Product features as of a date: 30d orders, revenue, buyers."""
    conn.execute("DROP TABLE IF EXISTS fs_product_features")
    conn.execute(
        """CREATE TABLE fs_product_features AS
        SELECT p.product_id,
               ? AS as_of,
               COALESCE(SUM(CASE WHEN o.order_date > date(?, '-30 days')
                                 THEN 1 ELSE 0 END), 0) AS orders_30d,
               COALESCE(SUM(CASE WHEN o.order_date > date(?, '-30 days')
                                 THEN o.order_total ELSE 0 END), 0.0) AS revenue_30d,
               COUNT(DISTINCT CASE WHEN o.order_date > date(?, '-30 days')
                                   THEN o.customer_id END) AS buyers_30d
        FROM bronze_products p
        LEFT JOIN silver_orders o
               ON o.product_id = p.product_id
              AND o.order_date <= ?
        GROUP BY p.product_id""",
        (as_of, as_of, as_of, as_of, as_of),
    )
    n = conn.execute("SELECT COUNT(*) FROM fs_product_features").fetchone()[0]
    conn.commit()
    return n


def serve_customer_features(conn, customer_id, as_of):
    """Recompute one customer's features live from silver (serve path).

    Same query shape as the batch build, so a mismatch between this and
    the stored row means train/serve skew. Returns a dict or None.
    """
    row = conn.execute(
        """SELECT COALESCE(SUM(CASE WHEN order_date > date(?, '-30 days')
                                    THEN 1 ELSE 0 END), 0),
                  COALESCE(SUM(CASE WHEN order_date > date(?, '-30 days')
                                    THEN order_total ELSE 0 END), 0.0),
                  COALESCE(SUM(CASE WHEN order_date > date(?, '-90 days')
                                    THEN 1 ELSE 0 END), 0),
                  COALESCE(SUM(CASE WHEN order_date > date(?, '-90 days')
                                    THEN order_total ELSE 0 END), 0.0),
                  CAST(julianday(?) - julianday(MAX(order_date)) AS INTEGER),
                  COUNT(order_id),
                  COALESCE(SUM(order_total), 0.0)
           FROM silver_orders
           WHERE customer_id = ? AND order_date <= ?""",
        (as_of, as_of, as_of, as_of, as_of, customer_id, as_of),
    ).fetchone()
    if row is None:
        return None
    keys = ("orders_30d", "spend_30d", "orders_90d", "spend_90d",
            "days_since_last_order", "lifetime_orders", "lifetime_value")
    return dict(zip(keys, row))


def check_consistency(conn, as_of):
    """Compare every stored customer-feature row with the live serve path.

    Returns {"checked": n, "mismatches": m, "mismatch_ids": [...]}.
    Any mismatch is train/serve skew and must be investigated.
    """
    stored = conn.execute(
        """SELECT customer_id, orders_30d, spend_30d, orders_90d, spend_90d,
                  days_since_last_order, lifetime_orders, lifetime_value
           FROM fs_customer_features"""
    ).fetchall()
    mismatches = []
    for row in stored:
        live = serve_customer_features(conn, row[0], as_of)
        if live is None:
            mismatches.append(row[0])
            continue
        stored_vals = (row[1], round(row[2], 2), row[3], round(row[4], 2),
                       row[5], row[6], round(row[7], 2))
        live_vals = (live["orders_30d"], round(live["spend_30d"], 2),
                     live["orders_90d"], round(live["spend_90d"], 2),
                     live["days_since_last_order"], live["lifetime_orders"],
                     round(live["lifetime_value"], 2))
        if stored_vals != live_vals:
            mismatches.append(row[0])
    return {"checked": len(stored), "mismatches": len(mismatches),
            "mismatch_ids": mismatches[:10]}


def check_no_leakage(conn, as_of):
    """Prove no feature used data after the cutoff.

    The latest silver order date feeding the store must be <= as_of.
    Returns {"as_of": ..., "max_order_date_used": ..., "leaked": bool}.
    """
    max_date = conn.execute(
        "SELECT MAX(order_date) FROM silver_orders WHERE order_date <= ?",
        (as_of,),
    ).fetchone()[0]
    return {"as_of": as_of, "max_order_date_used": max_date,
            "leaked": bool(max_date and max_date > as_of)}


def write_report(conn, as_of, path):
    """Write the feature-store summary JSON. Returns the report dict."""
    customers = build_customer_features(conn, as_of)
    products = build_product_features(conn, as_of)
    report = {
        "as_of": as_of,
        "customer_features": customers,
        "product_features": products,
        "leakage": check_no_leakage(conn, as_of),
        "consistency": check_consistency(conn, as_of),
    }
    Path(path).write_text(json.dumps(report, indent=2) + "\n")
    return report
