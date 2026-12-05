"""Synthetic, seeded title / escrow / recording data for the demo lakehouse.

All data is synthetic (seed 42). No real title order, borrower, parcel, or
county-recording data is used, and nothing here is a claim about any real
person, property, or transaction.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DAYS = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"]
STATES = ["CA", "TX", "FL", "AZ", "NY"]
COUNTIES = {"CA": ["Orange", "Los Angeles", "San Diego"], "TX": ["Harris", "Dallas", "Travis"],
            "FL": ["Miami-Dade", "Orange", "Broward"], "AZ": ["Maricopa", "Pima"],
            "NY": ["Erie", "Monroe"]}
PRODUCTS = ["purchase", "refinance", "new_construction", "equity_loan"]
STREETS = ["Maple", "Oak", "Cedar", "Pine", "Elm", "Willow", "Birch", "Aspen"]
FIRST = ["Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Jamie", "Robin"]
LAST = ["Smith", "Garcia", "Patel", "Nguyen", "Kim", "Johnson", "Brown", "Davis"]


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def generate(seed: int = 42) -> dict:
    """Return the seeded feeds.

    ``orders_day1`` / ``escrow`` / ``parcels`` / ``recordings`` are the day-1
    full loads. ``orders_cdc_day2`` and ``orders_cdc_day3`` are change feeds:
    inserts, status updates and deletes against the day-1 orders. The day-3
    feed adds a brand-new column (``wire_fraud_hold_flag``) to exercise
    schema evolution.
    """
    rng = _rng(seed)
    n_parcels = 60
    parcel_ids = [f"P-{1000 + i}" for i in range(n_parcels)]
    states = rng.choice(STATES, n_parcels)
    counties = [rng.choice(COUNTIES[s]) for s in states]
    parcels = pd.DataFrame({
        "parcel_id": parcel_ids,
        "county": counties,
        "state": states,
        "property_type": rng.choice(["single_family", "condo", "multi_family", "commercial"], n_parcels),
        "lot_size_sqft": rng.integers(1500, 20000, n_parcels),
        "year_built": rng.integers(1950, 2025, n_parcels),
    })

    n_orders = 60
    order_ids = [f"T-{10001 + i}" for i in range(n_orders)]
    order_parcels = rng.choice(parcel_ids, n_orders, replace=False)
    order_states = [parcels.set_index("parcel_id").loc[p, "state"] for p in order_parcels]
    order_counties = [parcels.set_index("parcel_id").loc[p, "county"] for p in order_parcels]
    borrowers = [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(n_orders)]
    orders = pd.DataFrame({
        "order_id": order_ids,
        "parcel_id": order_parcels,
        "county": order_counties,
        "state": order_states,
        "product_type": rng.choice(PRODUCTS, n_orders),
        "order_date": rng.choice(DAYS[:3], n_orders),
        "close_date": rng.choice(DAYS[2:], n_orders),
        "status": rng.choice(["open", "in_review", "cleared"], n_orders, p=[0.4, 0.35, 0.25]),
        "title_defect_flag": rng.choice([0, 1], n_orders, p=[0.9, 0.1]),
        "borrower_name": borrowers,
        "borrower_ssn_last4": [f"{int(x):04d}" for x in rng.integers(0, 10000, n_orders)],
        "loan_amount": np.round(rng.uniform(120_000, 950_000, n_orders), 2),
        "premium": np.round(rng.uniform(800, 5200, n_orders), 2),
    })
    # Planted defects in the day-1 feed (quarantine must catch them).
    orders = pd.concat([orders, orders.iloc[[3, 17, 41]]], ignore_index=True)  # 3 duplicate rows
    orders.loc[orders.index[-1], "parcel_id"] = None  # missing parcel on a dup
    orders.loc[orders.index[-2], "parcel_id"] = None  # missing parcel on a dup
    bad = orders.iloc[[5]].copy()
    bad["loan_amount"] = -250_000.00  # non-positive loan amount
    orders = pd.concat([orders, bad], ignore_index=True)

    escrow = pd.DataFrame({
        "escrow_id": [f"E-{20001 + i}" for i in range(n_orders)],
        "order_id": order_ids,
        "opened_date": rng.choice(DAYS[:3], n_orders),
        "expected_close_date": rng.choice(DAYS[2:], n_orders),
        "actual_close_date": [None if rng.random() < 0.7 else d for d in rng.choice(DAYS[2:], n_orders)],
        "escrow_amount": np.round(rng.uniform(100_000, 900_000, n_orders), 2),
        "status": rng.choice(["open", "funded", "closed"], n_orders, p=[0.5, 0.3, 0.2]),
    })

    n_rec = 40
    rec_orders = rng.choice(order_ids, n_rec, replace=False)
    order_lookup = orders.drop_duplicates("order_id").set_index("order_id")
    recordings = pd.DataFrame({
        "recording_id": [f"R-{30001 + i}" for i in range(n_rec)],
        "order_id": rec_orders,
        "parcel_id": [order_lookup.loc[o, "parcel_id"] for o in rec_orders],
        "doc_type": rng.choice(["deed", "mortgage", "release"], n_rec),
        "recorded_date": rng.choice(DAYS, n_rec),
        "county": [order_lookup.loc[o, "county"] for o in rec_orders],
    })
    # 2 recordings referencing an unknown order (referential-integrity defect).
    ghost = pd.DataFrame({
        "recording_id": ["R-39998", "R-39999"],
        "order_id": ["T-99998", "T-99999"],
        "parcel_id": ["P-1000", "P-1001"],
        "doc_type": ["deed", "mortgage"],
        "recorded_date": ["2026-11-18", "2026-11-19"],
        "county": ["Orange", "Harris"],
    })
    recordings = pd.concat([recordings, ghost], ignore_index=True)

    # Day-2 CDC: 5 status updates, 4 new orders, 1 delete (cancelled order).
    upd = orders.iloc[:5].copy()
    upd["status"] = "cleared"
    new_orders = pd.DataFrame({
        "order_id": [f"T-{10100 + i}" for i in range(4)],
        "parcel_id": rng.choice(parcel_ids, 4, replace=False),
        "county": ["Orange", "Harris", "Maricopa", "Erie"],
        "state": ["CA", "TX", "AZ", "NY"],
        "product_type": ["purchase", "refinance", "purchase", "equity_loan"],
        "order_date": ["2026-11-17"] * 4,
        "close_date": ["2026-11-20"] * 4,
        "status": ["open"] * 4,
        "title_defect_flag": [0, 0, 1, 0],
        "borrower_name": [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(4)],
        "borrower_ssn_last4": [f"{int(x):04d}" for x in rng.integers(0, 10000, 4)],
        "loan_amount": np.round(rng.uniform(150_000, 800_000, 4), 2),
        "premium": np.round(rng.uniform(900, 4800, 4), 2),
    })
    cdc_day2 = pd.concat([upd, new_orders], ignore_index=True)
    cdc_day2["_change_type"] = ["update"] * 5 + ["insert"] * 4
    dele = orders.iloc[[10]].copy()
    dele["_change_type"] = "delete"
    cdc_day2 = pd.concat([cdc_day2, dele], ignore_index=True)

    # Day-3 CDC: 3 more updates + 2 inserts, and the feed gains a new column.
    upd3 = orders.iloc[5:8].copy()
    upd3["status"] = "closed"
    new3 = new_orders.iloc[:2].copy()
    new3["order_id"] = ["T-10104", "T-10105"]
    cdc_day3 = pd.concat([upd3, new3], ignore_index=True)
    cdc_day3["_change_type"] = ["update"] * 3 + ["insert"] * 2
    cdc_day3["wire_fraud_hold_flag"] = [0, 0, 0, 1, 0]  # NEW column: schema evolution

    return {
        "orders_day1": orders,
        "escrow": escrow,
        "parcels": parcels,
        "recordings": recordings,
        "orders_cdc_day2": cdc_day2,
        "orders_cdc_day3": cdc_day3,
    }
