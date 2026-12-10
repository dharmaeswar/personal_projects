"""Synthetic PBM drug book and SQLite claim store.

The drug book is a small hand-built table of 12 synthetic drugs across 4
formulary tiers. Prices are in US cents per unit. Claim counts are fixed
seeded values, not sampled, so every run is reproducible.
"""

from __future__ import annotations

import sqlite3

import pandas as pd

# Baseline tier discounts: the fixed discount schedule a plain adjudication
# engine would apply (AWP x (1 - discount)). The optimizer must do better.
BASELINE_TIER_DISCOUNT = {1: 0.80, 2: 0.25, 3: 0.15, 4: 0.05}

# Minimum tier discounts the optimizer must preserve: a drug's optimized
# price may never exceed AWP x (1 - minimum discount) for its tier.
MIN_TIER_DISCOUNT = {1: 0.60, 2: 0.20, 3: 0.10, 4: 0.03}

# Pharmacy-access weight per drug (0-1): how much the network needs this
# drug reimbursed near its cap to keep pharmacies dispensing it. Specialty
# drugs score high, high-volume generics score low.
ACCESS_WEIGHT = {
    "atorvastatin": 0.20,
    "lisinopril": 0.20,
    "metformin": 0.20,
    "amoxicillin": 0.20,
    "humalog": 0.60,
    "januvia": 0.60,
    "eliquis": 0.60,
    "entresto": 0.60,
    "dupixent": 0.95,
    "stelara": 0.95,
    "humira": 0.95,
    "trulicity": 0.95,
}

_DRUG_ROWS = [
    # key, name, tier, awp_cents_per_unit, qty_per_claim, claims, floor_cents
    ("atorvastatin", "Atorvastatin 20mg", 1, 360, 90, 4200, 45),
    ("lisinopril", "Lisinopril 10mg", 1, 210, 90, 3800, 30),
    ("metformin", "Metformin 500mg", 1, 150, 180, 5100, 22),
    ("amoxicillin", "Amoxicillin 500mg", 1, 95, 30, 6400, 15),
    ("humalog", "Insulin Lispro 100u/mL", 2, 21375, 30, 1900, 12000),
    ("januvia", "Sitagliptin 100mg", 2, 1850, 30, 1500, 950),
    ("eliquis", "Apixaban 5mg", 2, 1620, 60, 2300, 800),
    ("entresto", "Sacubitril/Valsartan 97/103mg", 2, 1980, 60, 1100, 1050),
    ("dupixent", "Dupilumab 300mg", 3, 385000, 2, 320, 290000),
    ("stelara", "Ustekinumab 90mg", 3, 2450000, 1, 140, 1800000),
    ("trulicity", "Dulaglutide 1.5mg", 3, 98500, 4, 700, 70000),
    ("humira", "Adalimumab 40mg", 4, 720000, 2, 260, 540000),
]


def build_drug_table() -> pd.DataFrame:
    """Return the synthetic 12-drug book as a DataFrame."""
    rows = [
        {
            "drug_key": key,
            "name": name,
            "tier": tier,
            "awp_cents": awp,
            "qty_per_claim": qty,
            "claims": claims,
            "floor_cents": floor,
            "access_weight": ACCESS_WEIGHT[key],
            "channel": "mail" if tier >= 3 else "retail",
        }
        for key, name, tier, awp, qty, claims, floor in _DRUG_ROWS
    ]
    return pd.DataFrame(rows)


def baseline_prices(drugs: pd.DataFrame) -> pd.Series:
    """Fixed-schedule baseline price per unit (AWP x (1 - tier discount))."""
    return drugs.apply(
        lambda r: r["awp_cents"] * (1.0 - BASELINE_TIER_DISCOUNT[int(r["tier"])]),
        axis=1,
    )


def total_plan_cost_cents(drugs: pd.DataFrame, prices_cents) -> float:
    """Total plan-paid ingredient cost for a per-unit price vector."""
    volume = drugs["claims"] * drugs["qty_per_claim"]
    return float((volume * pd.Series(prices_cents, index=drugs.index)).sum())


def claims_to_sqlite(drugs: pd.DataFrame, months: int = 6) -> sqlite3.Connection:
    """Load a synthetic monthly claim rollup into an in-memory SQLite DB.

    One row per drug per month, with claim counts spread evenly across the
    months (the optimizer works on the book totals; the SQL layer is the
    reporting/aggregation shape a production pipeline uses).
    """
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE claims (drug_key TEXT, name TEXT, tier INTEGER, "
        "channel TEXT, month INTEGER, claims INTEGER, qty_per_claim INTEGER, "
        "awp_cents REAL, price_cents REAL)"
    )
    baseline = baseline_prices(drugs)
    baseline_by_key = dict(zip(drugs["drug_key"], baseline))
    for _, row in drugs.iterrows():
        per_month = int(row["claims"]) // months
        remainder = int(row["claims"]) - per_month * months
        for month in range(1, months + 1):
            month_claims = per_month + (remainder if month == 1 else 0)
            conn.execute(
                "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["drug_key"],
                    row["name"],
                    int(row["tier"]),
                    row["channel"],
                    month,
                    month_claims,
                    int(row["qty_per_claim"]),
                    float(row["awp_cents"]),
                    float(baseline_by_key[row["drug_key"]]),
                ),
            )
    conn.commit()
    return conn


def spend_by_tier(conn: sqlite3.Connection) -> pd.DataFrame:
    """Total baseline spend and claim count by formulary tier, via SQL."""
    return pd.read_sql_query(
        "SELECT tier, SUM(claims * qty_per_claim * price_cents) "
        "AS baseline_spend_cents, "
        "SUM(claims) AS claims FROM claims GROUP BY tier ORDER BY tier",
        conn,
    )


def spend_by_channel(conn: sqlite3.Connection) -> pd.DataFrame:
    """Total baseline spend and claim count by channel, via SQL."""
    return pd.read_sql_query(
        "SELECT channel, SUM(claims * qty_per_claim * price_cents) "
        "AS baseline_spend_cents, "
        "SUM(claims) AS claims FROM claims GROUP BY channel ORDER BY channel",
        conn,
    )
