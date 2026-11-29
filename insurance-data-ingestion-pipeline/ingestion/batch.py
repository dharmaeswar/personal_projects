"""Batch ingestion: synthetic policy / claims feeds landed as append-only
bronze Parquet. Mirrors a Glue ETL job reading S3 source files.

Spark equivalents are named in comments: ``dedupe_latest`` is
``ROW_NUMBER() OVER (PARTITION BY <key> ORDER BY ingested_at DESC)``.
"""

import numpy as np
import pandas as pd

SEED = 42

PRODUCTS = pd.DataFrame(
    [
        {"product_code": "TERM20", "product_name": "Term Life 20", "line": "Life"},
        {"product_code": "WLIFE", "product_name": "Whole Life", "line": "Life"},
        {"product_code": "ULIFE", "product_name": "Universal Life", "line": "Life"},
        {"product_code": "ANN", "product_name": "Fixed Annuity", "line": "Annuity"},
    ]
)


def seed_policies(n=120, seed=SEED):
    """Synthetic policy feed. Includes deliberate bad rows (negative premium,
    missing product, duplicate delivery) so quality gates have work to do."""
    rng = np.random.default_rng(seed)
    ids = [f"POL-{10000 + i}" for i in range(n)]
    df = pd.DataFrame(
        {
            "policy_id": ids,
            "holder_name": [f"Holder {i}" for i in range(n)],
            "product_code": rng.choice(PRODUCTS["product_code"], size=n),
            "issue_date": pd.to_datetime("2020-01-01")
            + pd.to_timedelta(rng.integers(0, 2200, size=n), unit="D"),
            "annual_premium": np.round(rng.uniform(400, 12000, size=n), 2),
            "face_amount": rng.choice([100000, 250000, 500000, 1000000], size=n),
            "status": rng.choice(
                ["ACTIVE", "LAPSED", "SURRENDERED"], size=n, p=[0.8, 0.12, 0.08]
            ),
            "ingested_at": pd.Timestamp("2026-11-29"),
        }
    )
    # Deliberate bad rows: one negative premium, one unknown product code.
    df.loc[3, "annual_premium"] = -250.0
    df.loc[7, "product_code"] = "UNKNOWN"
    # Deliberate duplicate delivery of one policy (same key, older ingest).
    dup = df.iloc[[10]].copy()
    dup["ingested_at"] = pd.Timestamp("2026-11-28")
    dup["annual_premium"] = 999.0
    return pd.concat([df, dup], ignore_index=True)


def seed_claims(n=200, seed=SEED):
    """Synthetic claims feed. Includes an orphan claim (policy does not exist)
    and a duplicate delivery."""
    rng = np.random.default_rng(seed + 1)
    policy_ids = [f"POL-{10000 + i}" for i in range(120)]
    df = pd.DataFrame(
        {
            "claim_id": [f"CLM-{20000 + i}" for i in range(n)],
            "policy_id": rng.choice(policy_ids, size=n),
            "claim_date": pd.to_datetime("2024-01-01")
            + pd.to_timedelta(rng.integers(0, 700, size=n), unit="D"),
            "claim_amount": np.round(rng.uniform(500, 90000, size=n), 2),
            "claim_type": rng.choice(
                ["DEATH", "DISABILITY", "MATURITY", "SURRENDER"], size=n
            ),
            "ingested_at": pd.Timestamp("2026-11-29"),
        }
    )
    df.loc[5, "policy_id"] = "POL-99999"  # orphan claim
    dup = df.iloc[[11]].copy()
    dup["ingested_at"] = pd.Timestamp("2026-11-28")
    return pd.concat([df, dup], ignore_index=True)


def dedupe_latest(df, key):
    """Keep the newest row per key. Spark: ROW_NUMBER() OVER
    (PARTITION BY key ORDER BY ingested_at DESC) + filter rn = 1."""
    return (
        df.sort_values("ingested_at", ascending=False)
        .drop_duplicates(subset=[key], keep="first")
        .reset_index(drop=True)
    )


def land_bronze(df, path):
    """Append-only bronze write. Spark: df.write.mode("append").parquet(path)."""
    df.to_parquet(path, index=False)
    return len(df)
