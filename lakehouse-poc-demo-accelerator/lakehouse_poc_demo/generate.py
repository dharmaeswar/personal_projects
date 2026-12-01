"""Lakehouse POC Demo Accelerator.

Seeded synthetic retail data for a Solutions Engineer live demo.
All data is synthetic (seed 42); nothing here is real customer data.
"""
import random
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

SEED = 42
REGIONS = ["West", "East", "Central", "South"]
CATEGORIES = ["Electronics", "Apparel", "Home", "Grocery"]
CHANNELS = ["web", "mobile", "store"]


def generate(seed: int = SEED, n_customers: int = 120, n_orders: int = 600,
             n_clicks: int = 2400, days: int = 7):
    """Generate customers, orders and clickstream events.

    Plants deliberate defects so the demo shows data quality live:
    6 duplicate orders, 4 negative amounts, 3 unknown-customer orders,
    5 late-arriving click events.
    """
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    start = date(2026, 11, 20)

    customers = pd.DataFrame([
        {
            "customer_id": f"C{i:04d}",
            "email": f"customer{i:04d}@example.com",
            "region": rng.choice(REGIONS),
            "signup_date": start - timedelta(days=rng.randint(30, 900)),
            "segment": rng.choice(["new", "regular", "vip"]),
        }
        for i in range(1, n_customers + 1)
    ])

    orders = []
    for i in range(1, n_orders + 1):
        cust = rng.choice(customers["customer_id"].tolist())
        day = start + timedelta(days=rng.randint(0, days - 1))
        orders.append({
            "order_id": f"O{i:05d}",
            "customer_id": cust,
            "order_date": day.isoformat(),
            "category": rng.choice(CATEGORIES),
            "channel": rng.choice(CHANNELS),
            "amount": round(float(np_rng.lognormal(mean=4.0, sigma=0.8)), 2),
            "ingested_at": datetime.combine(day, datetime.min.time()).isoformat(),
        })
    orders = pd.DataFrame(orders)

    # Planted defects (defect counts are part of the demo script).
    dupes = orders.iloc[:6].copy()
    orders = pd.concat([orders, dupes], ignore_index=True)  # 6 duplicate orders
    bad_amount = orders.iloc[6:10].copy()
    bad_amount["amount"] = -bad_amount["amount"]
    bad_amount["order_id"] = [f"O9{i:03d}" for i in range(901, 905)]
    orders = pd.concat([orders, bad_amount], ignore_index=True)  # 4 negative amounts
    ghost = orders.iloc[10:13].copy()
    ghost["customer_id"] = ["C9999", "C9998", "C9997"]
    ghost["order_id"] = ["O9911", "O9912", "O9913"]
    orders = pd.concat([orders, ghost], ignore_index=True)  # 3 unknown customers

    clicks = []
    for i in range(1, n_clicks + 1):
        cust = rng.choice(customers["customer_id"].tolist())
        day = start + timedelta(days=rng.randint(0, days - 1))
        ts = datetime.combine(day, datetime.min.time()) + timedelta(
            seconds=rng.randint(0, 86399))
        clicks.append({
            "event_id": f"E{i:05d}",
            "customer_id": cust,
            "event_time": ts.isoformat(),
            "ingested_at": (ts + timedelta(seconds=rng.randint(0, 7200))).isoformat(),
            "event_type": rng.choice(["view", "add_to_cart", "purchase", "search"]),
            "page": rng.choice(["/home", "/product", "/cart", "/checkout"]),
        })
    clicks = pd.DataFrame(clicks)
    # 5 late-arriving events: event_time 3 days before their ingest batch.
    late = clicks.iloc[:5].copy()
    late["event_time"] = (pd.to_datetime(late["event_time"])
                          - pd.Timedelta(days=3)).dt.strftime("%Y-%m-%dT%H:%M:%S")
    late["ingested_at"] = (pd.to_datetime(late["ingested_at"])
                           + pd.Timedelta(days=3)).dt.strftime("%Y-%m-%dT%H:%M:%S")
    late["event_id"] = [f"E9{i:03d}" for i in range(901, 906)]
    clicks = pd.concat([clicks, late], ignore_index=True)

    return {"customers": customers, "orders": orders, "clicks": clicks}


def defect_summary(data: dict) -> dict:
    """Counts the planted defects, for the demo script and tests."""
    orders = data["orders"]
    return {
        "duplicate_order_ids": int(orders.duplicated("order_id").sum()),
        "negative_amounts": int((orders["amount"] < 0).sum()),
        "unknown_customers": int(
            (~orders["customer_id"].isin(data["customers"]["customer_id"])).sum()),
        "total_orders": len(orders),
    }
