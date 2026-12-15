"""Synthetic seeded source data.

All data is synthetic and seeded (seed 42). No real store, customer, or
transaction data is used, and nothing here is a claim about any real company.
"""

import random
from datetime import datetime, timedelta

PRODUCTS = [
    ("P01", "coffee", 4.95),
    ("P02", "coffee", 5.45),
    ("P03", "tea", 3.95),
    ("P04", "food", 6.50),
    ("P05", "food", 8.25),
    ("P06", "merch", 24.95),
    ("P07", "coffee", 6.95),
    ("P08", "tea", 4.45),
    ("P09", "food", 5.75),
    ("P10", "merch", 14.95),
]

STORES = ["S001", "S002", "S003", "S004", "S005"]
CHANNELS = ["in-store", "mobile", "drive-thru"]
PAYMENT_TYPES = ["card", "cash", "app"]
BASE_DATE = datetime(2026, 11, 16, 0, 0, 0)


def product_dimension():
    """Small product dimension (the broadcast-join side)."""
    return [
        {"product_id": pid, "category": cat, "unit_price": price}
        for pid, cat, price in PRODUCTS
    ]


def generate_transactions(seed=42, n=500, bad=12, base_date=BASE_DATE):
    """Batch source: store transactions. `bad` extra rows are injected faults
    (duplicate keys, null amounts, negative amounts, future timestamps) so
    the quality layer has real failures to catch."""
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        pid, cat, price = rng.choice(PRODUCTS)
        qty = rng.randint(1, 4)
        ts = base_date + timedelta(
            days=rng.randint(0, 13),
            hours=rng.randint(6, 20),
            minutes=rng.randint(0, 59),
        )
        rows.append(
            {
                "transaction_id": f"T{i:05d}",
                "store_id": rng.choice(STORES),
                "product_id": pid,
                "category": cat,
                "quantity": qty,
                "amount": round(price * qty, 2),
                "channel": rng.choice(CHANNELS),
                "payment_type": rng.choice(PAYMENT_TYPES),
                "customer_id": f"C{rng.randint(1000, 1099):04d}",
                "event_ts": ts.isoformat(),
                "ingested_at": (ts + timedelta(minutes=rng.randint(0, 30))).isoformat(),
            }
        )
    # Injected faults, each identifiable by its transaction_id prefix.
    for j in range(bad):
        row = dict(rows[j])
        kind = j % 4
        if kind == 0:  # duplicate key: same transaction_id as an earlier row
            row["transaction_id"] = rows[0]["transaction_id"]
            row["ingested_at"] = (base_date + timedelta(days=14)).isoformat()
        elif kind == 1:  # null amount
            row["transaction_id"] = f"BAD{j:03d}"
            row["amount"] = None
        elif kind == 2:  # negative amount
            row["transaction_id"] = f"BAD{j:03d}"
            row["amount"] = -round(abs(row["amount"]), 2)
        else:  # future timestamp
            row["transaction_id"] = f"BAD{j:03d}"
            row["event_ts"] = (base_date + timedelta(days=60)).isoformat()
        rows.append(row)
    return rows


def generate_loyalty_events(seed=42, n=200, base_date=BASE_DATE):
    """Streaming source: loyalty earn/redeem events, in arrival order."""
    rng = random.Random(seed + 1)
    rows = []
    for i in range(n):
        ts = base_date + timedelta(
            days=rng.randint(0, 13),
            hours=rng.randint(6, 20),
            minutes=rng.randint(0, 59),
        )
        rows.append(
            {
                "event_id": f"L{i:05d}",
                "customer_id": f"C{rng.randint(1000, 1099):04d}",
                "event_type": rng.choice(["earn", "redeem"]),
                "points": rng.choice([10, 25, 50, 100]),
                "event_ts": ts.isoformat(),
            }
        )
    return rows
