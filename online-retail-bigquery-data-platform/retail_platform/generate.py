"""Seeded synthetic data generator for the online retail data platform.

All data is synthetic (seed 42). No real Home Depot, customer, order, or
product data is used, and nothing here describes a real company's traffic
or a production pipeline.
"""
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 42
BASE_DATE = datetime(2026, 11, 1, 0, 0, 0)
DAYS = 30

CATEGORIES = [
    ("Tools", "Hardware"),
    ("Appliances", "Home"),
    ("Lumber", "Building Materials"),
    ("Paint", "Decor"),
    ("Garden", "Outdoor"),
    ("Electrical", "Hardware"),
    ("Plumbing", "Hardware"),
    ("Flooring", "Decor"),
]
CHANNELS = ["online", "store-pickup", "delivery"]
DEVICES = ["web", "mobile-app", "mobile-web"]
EVENT_TYPES = ["view", "cart", "purchase"]
STATES = ["GA", "FL", "TX", "NY", "CA", "OH", "NC", "VA", "TN", "AL"]


def _ts(rng, day_offset=None):
    day = day_offset if day_offset is not None else rng.randrange(DAYS)
    return BASE_DATE + timedelta(
        days=day, hours=rng.randrange(24), minutes=rng.randrange(60),
        seconds=rng.randrange(60))


def generate(out_dir, seed=SEED):
    """Write synthetic source CSVs. Returns a dict of row counts."""
    rng = random.Random(seed)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    customers = []
    for i in range(1, 401):
        customers.append({
            "customer_id": f"C{i:05d}",
            "email": f"customer{i}@example.com" if i % 137 else "",
            "first_name": f"First{i}",
            "last_name": f"Last{i}",
            "state": rng.choice(STATES),
            "signup_date": (BASE_DATE - timedelta(days=rng.randrange(30, 900))).date().isoformat(),
            "channel": rng.choice(["online", "store"]),
        })

    products = []
    for i in range(1, 151):
        cat, dept = CATEGORIES[i % len(CATEGORIES)]
        products.append({
            "product_id": f"P{i:05d}",
            "sku": f"SKU-{100000 + i}",
            "name": f"{cat} Item {i}",
            "category": cat,
            "department": dept,
            "price": round(rng.uniform(4.99, 899.99), 2),
        })

    orders = []
    oid = 1
    for _ in range(2500):
        orders.append({
            "order_id": f"O{oid:06d}",
            "customer_id": rng.choice(customers)["customer_id"],
            "product_id": rng.choice(products)["product_id"],
            "quantity": rng.choice([1, 1, 1, 2, 2, 3, 4]),
            "unit_price": round(rng.uniform(4.99, 899.99), 2),
            "order_ts": _ts(rng).isoformat(),
            "channel": rng.choice(CHANNELS),
            "store_id": f"S{rng.randrange(1, 60):04d}",
            "status": rng.choice(["completed", "completed", "completed", "returned", "cancelled"]),
        })
        oid += 1
    # Planted defects: 8 duplicate order_ids, 5 negative quantities,
    # 6 unknown customers, 4 unknown products.
    for j in range(8):
        dup = dict(orders[j])
        dup["order_ts"] = _ts(rng).isoformat()
        orders.append(dup)
    for j in range(5):
        bad = dict(orders[100 + j])
        bad["order_id"] = f"O{oid:06d}"; oid += 1
        bad["quantity"] = -1
        orders.append(bad)
    for j in range(6):
        bad = dict(orders[200 + j])
        bad["order_id"] = f"O{oid:06d}"; oid += 1
        bad["customer_id"] = f"C9{j}999"
        orders.append(bad)
    for j in range(4):
        bad = dict(orders[300 + j])
        bad["order_id"] = f"O{oid:06d}"; oid += 1
        bad["product_id"] = f"P9{j}999"
        orders.append(bad)

    clicks = []
    eid = 1
    max_ts = BASE_DATE + timedelta(days=DAYS - 1, hours=23)
    for _ in range(6000):
        clicks.append({
            "event_id": f"E{eid:06d}",
            "customer_id": rng.choice(customers)["customer_id"],
            "session_id": f"SES{rng.randrange(1, 2000):05d}",
            "event_type": rng.choice(EVENT_TYPES),
            "product_id": rng.choice(products)["product_id"],
            "event_ts": _ts(rng).isoformat(),
            "device": rng.choice(DEVICES),
        })
        eid += 1
    # Planted defects: 10 duplicate event_ids, 5 unknown products,
    # 12 late events (older than the 2-hour watermark at end of stream).
    for j in range(10):
        dup = dict(clicks[j])
        clicks.append(dup)
    for j in range(5):
        bad = dict(clicks[500 + j])
        bad["event_id"] = f"E{eid:06d}"; eid += 1
        bad["product_id"] = f"P9{j}999"
        clicks.append(bad)
    # Arrival order is time order (as in a real stream), except the 12
    # late events, which arrive at the end with stale timestamps.
    late_events = []
    for j in range(12):
        late = dict(clicks[1000 + j])
        late["event_id"] = f"E{eid:06d}"; eid += 1
        late["event_ts"] = (max_ts - timedelta(hours=5)).isoformat()
        late_events.append(late)
    clicks = sorted(clicks, key=lambda c: c["event_ts"]) + late_events

    inventory = []
    for p in products:
        for s in range(1, 6):
            inventory.append({
                "product_id": p["product_id"],
                "store_id": f"S{s:04d}",
                "on_hand": rng.randrange(0, 120),
                "snapshot_ts": (BASE_DATE + timedelta(days=DAYS - 1)).isoformat(),
            })

    counts = {}
    for name, rows in [("customers", customers), ("products", products),
                       ("orders", orders), ("clicks", clicks),
                       ("inventory", inventory)]:
        with open(out / f"{name}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        counts[name] = len(rows)
    return counts


if __name__ == "__main__":
    import sys
    print(generate(sys.argv[1] if len(sys.argv) > 1 else "data"))
