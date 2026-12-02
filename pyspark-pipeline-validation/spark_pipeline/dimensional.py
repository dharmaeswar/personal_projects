"""Star-schema retail mart built from the cleansed layer.

Mirrors dimensional design for a warehouse / data mart: dim_product and
dim_date carry surrogate keys, fact_sales sits at one row per
event_date x product_code x region x channel with foreign keys to both
dimensions, and `validate_star_schema` checks FK integrity, grain
uniqueness, non-negative measures, and revenue reconciliation back to
the cleansed layer — the same checks a warehouse load would run before
a mart is published.
"""
import pandas as pd

from .data import ALLOWED_END, ALLOWED_START, PRODUCT_DIM


def build_dim_product():
    """dim_product: surrogate product_key, natural key product_code.

    Mirrors a dimension load: one row per product, surrogate key assigned
    in product_code order, category and unit price as attributes.
    """
    dim = PRODUCT_DIM[["product_code", "product_category", "unit_price"]].copy()
    dim = dim.sort_values("product_code").reset_index(drop=True)
    dim.insert(0, "product_key", range(1, len(dim) + 1))
    return dim


def build_dim_date(start=ALLOWED_START, end=ALLOWED_END):
    """dim_date: one row per calendar date, date_key = YYYYMMDD.

    Mirrors a calendar dimension: year, month, day, quarter, weekday
    name, and a weekend flag for every date in the window.
    """
    dates = pd.date_range(start, end, freq="D")
    dim = pd.DataFrame({"date": dates})
    dim["date_key"] = dim["date"].dt.strftime("%Y%m%d").astype(int)
    dim["year"] = dim["date"].dt.year
    dim["month"] = dim["date"].dt.month
    dim["day"] = dim["date"].dt.day
    dim["quarter"] = dim["date"].dt.quarter
    dim["weekday"] = dim["date"].dt.day_name()
    dim["is_weekend"] = dim["date"].dt.day_of_week >= 5
    dim["date"] = dim["date"].dt.strftime("%Y-%m-%d")
    return dim


def build_fact_sales(cleansed):
    """fact_sales: one row per event_date x product_code x region x channel.

    Measures are total_revenue, total_quantity, and orders (event count).
    Foreign keys are product_code (to dim_product) and date_key
    (to dim_date). Mirrors GROUP BY ... with sum()/count() in Spark SQL.
    """
    fact = (
        cleansed.groupby(["event_date", "product_code", "region", "channel"], as_index=False)
        .agg(
            total_revenue=("amount", "sum"),
            total_quantity=("quantity", "sum"),
            orders=("event_id", "count"),
        )
        .sort_values(["event_date", "product_code", "region", "channel"])
        .reset_index(drop=True)
    )
    fact["total_revenue"] = fact["total_revenue"].round(2)
    fact["date_key"] = (
        pd.to_datetime(fact["event_date"]).dt.strftime("%Y%m%d").astype(int)
    )
    return fact[
        ["date_key", "event_date", "product_code", "region", "channel",
         "total_revenue", "total_quantity", "orders"]
    ]


def validate_star_schema(fact, dim_product, dim_date, cleansed_total_revenue):
    """Validate the mart: FK integrity, grain, measures, reconciliation.

    Returns a list of (check, status, detail) rows, same shape as the
    pipeline quality checks.
    """
    results = []

    missing_products = set(fact["product_code"]) - set(dim_product["product_code"])
    results.append((
        "fk_product",
        "PASS" if not missing_products else "FAIL",
        "all fact products in dim_product" if not missing_products
        else f"missing products={sorted(missing_products)}",
    ))

    missing_dates = set(fact["date_key"]) - set(dim_date["date_key"])
    results.append((
        "fk_date",
        "PASS" if not missing_dates else "FAIL",
        "all fact dates in dim_date" if not missing_dates
        else f"missing dates={sorted(missing_dates)}",
    ))

    grain_cols = ["date_key", "product_code", "region", "channel"]
    dupes = int(fact.duplicated(grain_cols).sum())
    results.append((
        "grain_unique",
        "PASS" if dupes == 0 else "FAIL",
        f"duplicate grain rows={dupes}",
    ))

    bad_measures = int(
        ((fact["total_revenue"] < 0) | (fact["total_quantity"] <= 0)
         | (fact["orders"] <= 0)).sum()
    )
    results.append((
        "measures_non_negative",
        "PASS" if bad_measures == 0 else "FAIL",
        f"bad measure rows={bad_measures}",
    ))

    fact_revenue = round(float(fact["total_revenue"].sum()), 2)
    diff = abs(fact_revenue - round(float(cleansed_total_revenue), 2))
    results.append((
        "revenue_reconciled",
        "PASS" if diff <= 0.01 else "FAIL",
        f"fact_revenue={fact_revenue}, cleansed_revenue={round(float(cleansed_total_revenue), 2)}, diff={diff}",
    ))
    return results


def render_dimensional_report(fact, dim_product, dim_date, checks):
    """Render the mart shape and its validation checks as plain text."""
    lines = [
        "DIMENSIONAL MART REPORT",
        f"dim_product rows={len(dim_product)} dim_date rows={len(dim_date)} fact_sales rows={len(fact)}",
        f"fact revenue=${round(float(fact['total_revenue'].sum()), 2)} "
        f"fact quantity={int(fact['total_quantity'].sum())} orders={int(fact['orders'].sum())}",
        f"checks: {sum(1 for _, s, _ in checks if s == 'PASS')}/{len(checks)} passed",
    ]
    for check, status, detail in checks:
        lines.append(f"  {check}: {status} ({detail})")
    return "\n".join(lines) + "\n"
