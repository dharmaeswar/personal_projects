"""Silver transforms: PySpark-style DataFrame operations over pandas.

Every function names the Spark operation it mirrors. Bad rows are
quarantined with a reason instead of being silently dropped or loaded.
"""

import pandas as pd


def cleanse_policies(df, products):
    """Spark: withColumn casts + filter + broadcast join to product dim.
    Returns (clean_df, quarantined_df)."""
    clean = df.copy()
    quarantined = []

    bad_premium = clean["annual_premium"] <= 0
    quarantined.append(
        clean[bad_premium].assign(quarantine_reason="non_positive_premium")
    )
    clean = clean[~bad_premium]

    unknown_product = ~clean["product_code"].isin(products["product_code"])
    quarantined.append(
        clean[unknown_product].assign(quarantine_reason="unknown_product_code")
    )
    clean = clean[~unknown_product]

    # Derived columns: withColumn("policy_age_years", ...), withColumn("premium_band", ...)
    clean = clean.assign(
        policy_age_years=(
            (pd.Timestamp("2026-11-29") - clean["issue_date"]).dt.days / 365.25
        ).round(1),
        premium_band=pd.cut(
            clean["annual_premium"],
            bins=[0, 1000, 5000, 12000],
            labels=["LOW", "MEDIUM", "HIGH"],
        ).astype(str),
    )
    # Broadcast join against the 4-row product dimension.
    clean = clean.merge(products, on="product_code", how="left")
    quarantine = (
        pd.concat(quarantined, ignore_index=True)
        if quarantined
        else pd.DataFrame(columns=list(df.columns) + ["quarantine_reason"])
    )
    return clean.reset_index(drop=True), quarantine


def cleanse_claims(df, policy_ids):
    """Spark: filter orphan claims (anti-join on policy_id) + casts.
    Returns (clean_df, quarantined_df)."""
    orphan = ~df["policy_id"].isin(policy_ids)
    quarantine = df[orphan].assign(quarantine_reason="orphan_claim_no_policy")
    clean = df[~orphan].copy()
    clean = clean.assign(
        claim_amount=clean["claim_amount"].astype(float),
        claim_year=clean["claim_date"].dt.year,
    )
    return clean.reset_index(drop=True), quarantine.reset_index(drop=True)


def join_policy_claims(policies, claims):
    """Spark: policies.join(claims, "policy_id", "left") + groupBy aggregate.
    One row per policy with claim counts and totals."""
    agg = (
        claims.groupby("policy_id")
        .agg(
            claim_count=("claim_id", "count"),
            total_claim_amount=("claim_amount", "sum"),
            latest_claim_date=("claim_date", "max"),
        )
        .reset_index()
    )
    joined = policies.merge(agg, on="policy_id", how="left")
    joined["claim_count"] = joined["claim_count"].fillna(0).astype(int)
    joined["total_claim_amount"] = joined["total_claim_amount"].fillna(0.0)
    return joined
