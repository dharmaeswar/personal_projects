"""Data-quality gates. Each check returns (passed, offending_rows).
A failed gate blocks the mart publish in the job runner.
"""

import pandas as pd


def check_not_null(df, columns):
    """dbt test: not_null on each listed column."""
    bad = df[df[columns].isna().any(axis=1)]
    return len(bad) == 0, bad


def check_unique(df, column):
    """dbt test: unique on the key column."""
    dupes = df[df.duplicated(subset=[column], keep=False)]
    return len(dupes) == 0, dupes


def check_range(df, column, low, high):
    """dbt test: accepted range on a numeric column."""
    bad = df[(df[column] < low) | (df[column] > high)]
    return len(bad) == 0, bad


def check_freshness(df, column, max_age_days, as_of=pd.Timestamp("2026-11-29")):
    """Freshness gate: newest row must be within max_age_days of as_of."""
    if df.empty:
        return False, df
    newest = df[column].max()
    return (as_of - newest).days <= max_age_days, pd.DataFrame(
        [{"newest": newest, "max_age_days": max_age_days}]
    )


def run_all_gates(policies, claims, marts):
    """Run the full gate set; returns a list of (gate, passed, bad_count)."""
    results = []
    for name, fn in [
        ("policies.policy_id not null", lambda: check_not_null(policies, ["policy_id"])),
        ("policies.policy_id unique", lambda: check_unique(policies, "policy_id")),
        (
            "policies.premium in range",
            lambda: check_range(policies, "annual_premium", 0.01, 100000),
        ),
        ("claims.claim_id unique", lambda: check_unique(claims, "claim_id")),
        (
            "claims.amount in range",
            lambda: check_range(claims, "claim_amount", 0.01, 500000),
        ),
        (
            "policies freshness <= 7d",
            lambda: check_freshness(policies, "ingested_at", 7),
        ),
    ]:
        passed, bad = fn()
        results.append((name, passed, len(bad)))
    for mart_name, mart in marts.items():
        passed, bad = check_not_null(mart, [mart.columns[0]])
        results.append((f"{mart_name} key not null", passed, len(bad)))
    return results
