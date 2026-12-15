"""Data-quality checks with quarantine.

Every check returns a CheckResult; a failed batch is quarantined with the
reason attached instead of being released downstream. A batch that fails
row-count, duplicate-key, or freshness checks never reaches gold.
"""

from dataclasses import dataclass

import pandas as pd


@dataclass
class CheckResult:
    name: str
    passed: bool
    failed_rows: int
    detail: str


def check_row_count(df, minimum):
    n = len(df)
    return CheckResult(
        "row_count",
        n >= minimum,
        0 if n >= minimum else minimum - n,
        f"{n} rows, minimum {minimum}",
    )


def check_duplicate_keys(df, key):
    dups = int(df.duplicated(subset=[key]).sum())
    return CheckResult(
        "duplicate_keys",
        dups == 0,
        dups,
        f"{dups} duplicate {key} values",
    )


def check_null_rate(df, column, max_rate):
    if len(df) == 0:
        return CheckResult(f"null_rate:{column}", False, 0, "empty frame")
    rate = float(df[column].isna().mean())
    failed = int(df[column].isna().sum())
    return CheckResult(
        f"null_rate:{column}",
        rate <= max_rate,
        failed,
        f"null rate {rate:.3f} in {column}, max {max_rate}",
    )


def check_amount_range(df, lo=0.0, hi=10000.0):
    bad = df[(df["amount"].notna()) & ((df["amount"] <= lo) | (df["amount"] > hi))]
    return CheckResult(
        "amount_range",
        len(bad) == 0,
        len(bad),
        f"{len(bad)} rows with amount outside ({lo}, {hi}]",
    )


def check_freshness(df, ts_col, now, max_age_minutes):
    newest = pd.to_datetime(df[ts_col]).max()
    age_min = (pd.Timestamp(now) - newest).total_seconds() / 60.0
    return CheckResult(
        "freshness",
        age_min <= max_age_minutes,
        0 if age_min <= max_age_minutes else 1,
        f"newest {ts_col} is {age_min:.1f} min old, max {max_age_minutes}",
    )


def check_batch(df, now, minimum_rows=100, max_age_minutes=60 * 24 * 15):
    """Run the full batch suite. Returns a list of CheckResult."""
    return [
        check_row_count(df, minimum_rows),
        check_duplicate_keys(df, "transaction_id"),
        check_null_rate(df, "amount", 0.0),
        check_amount_range(df),
        check_freshness(df, "event_ts", now, max_age_minutes),
    ]


def quarantine(df, mask, reason):
    """Split a frame into clean rows and quarantined rows, tagging the reason.
    Quarantined rows are never silently dropped."""
    bad = df[mask].copy()
    bad["quarantine_reason"] = reason
    clean = df[~mask].reset_index(drop=True)
    return clean, bad.reset_index(drop=True)
