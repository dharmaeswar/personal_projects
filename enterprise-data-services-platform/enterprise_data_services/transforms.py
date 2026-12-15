"""Spark-style transforms, run locally with pandas.

Every function names the Spark operation it mirrors, so the same logic maps
one-to-one onto a real PySpark job — swap the DataFrame calls for Spark
equivalents and the logic is unchanged.
"""

import pandas as pd


def dedupe_latest(df):
    """ROW_NUMBER() OVER (PARTITION BY transaction_id ORDER BY ingested_at
    DESC) + filter rn = 1: keep the latest copy of each transaction."""
    ordered = df.sort_values("ingested_at", ascending=False)
    return ordered.drop_duplicates(subset=["transaction_id"], keep="first").reset_index(drop=True)


def with_derived_columns(df):
    """withColumn("amount_band", ...) / withColumn("is_high_value", ...)."""
    out = df.copy()
    out["amount_band"] = pd.cut(
        out["amount"], bins=[-1, 10, 25, float("inf")], labels=["small", "medium", "large"]
    )
    out["is_high_value"] = out["amount"] >= 25
    return out


def filter_valid(df, now):
    """WHERE amount > 0 AND quantity > 0 AND event_ts <= now."""
    out = df.copy()
    out["event_ts"] = pd.to_datetime(out["event_ts"])
    mask = (out["amount"] > 0) & (out["quantity"] > 0) & (out["event_ts"] <= pd.Timestamp(now))
    return out[mask].reset_index(drop=True)


def join_product_dim(df, dim_rows):
    """Broadcast join against the small product dimension."""
    dim = pd.DataFrame(dim_rows)
    return df.merge(dim, on="product_id", how="left", suffixes=("", "_dim"))


def aggregate_daily(df):
    """GROUP BY event_date, store_id, category: sum(amount), count(*)."""
    out = df.copy()
    out["event_date"] = pd.to_datetime(out["event_ts"]).dt.date.astype(str)
    grouped = out.groupby(["event_date", "store_id", "category"], as_index=False).agg(
        total_amount=("amount", "sum"), txn_count=("transaction_id", "count")
    )
    return grouped


def aggregate_loyalty(df):
    """GROUP BY customer_id, event_type: sum(points), count(*)."""
    grouped = df.groupby(["customer_id", "event_type"], as_index=False).agg(
        total_points=("points", "sum"), event_count=("event_id", "count")
    )
    return grouped
