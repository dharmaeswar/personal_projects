"""Data quality and latency checks on landed batches.

Mirrors the SQL validation an operations engineer runs when a
downstream team reports stale or wrong data: row-count and null checks,
duplicate-key checks, and freshness (how old the newest data is)
against the latency SLA. A batch that fails a hard check is quarantined
instead of being released downstream.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd


@dataclass
class BatchCheck:
    """Result of validating one landed data batch."""

    batch_id: str
    table: str
    passed: bool
    findings: list[str] = field(default_factory=list)
    quarantined: bool = False


def freshness_minutes(newest_timestamp: datetime, now: datetime) -> float:
    """How old the newest row in a batch is, in minutes."""
    return (now - newest_timestamp).total_seconds() / 60.0


def check_batch(
    batch_id: str,
    table: str,
    df: pd.DataFrame,
    *,
    key_columns: list[str],
    expected_min_rows: int,
    max_null_rate: float = 0.05,
    newest_timestamp: datetime | None = None,
    now: datetime | None = None,
    max_latency_minutes: int | None = None,
) -> BatchCheck:
    """Validate one batch. Hard failures (empty, duplicates, stale data)
    fail the batch and quarantine it; soft findings are reported but
    do not fail it on their own.
    """
    findings: list[str] = []
    hard_fail = False

    if df.empty:
        findings.append("FAIL: batch is empty (0 rows landed)")
        return BatchCheck(batch_id, table, False, findings, quarantined=True)

    if len(df) < expected_min_rows:
        findings.append(
            f"FAIL: row count {len(df)} below expected minimum {expected_min_rows}"
        )
        hard_fail = True
    else:
        findings.append(f"OK: row count {len(df)} meets minimum {expected_min_rows}")

    dupes = int(df.duplicated(subset=key_columns).sum()) if key_columns else 0
    if dupes:
        findings.append(
            f"FAIL: {dupes} duplicate rows on key {key_columns}"
        )
        hard_fail = True
    else:
        findings.append(f"OK: no duplicate keys on {key_columns}")

    for col in df.columns:
        null_rate = float(df[col].isna().mean())
        if null_rate > max_null_rate:
            findings.append(
                f"WARN: column {col} null rate {null_rate:.1%} exceeds {max_null_rate:.0%}"
            )

    if newest_timestamp is not None and max_latency_minutes is not None:
        ref = now or datetime.now()
        age = freshness_minutes(newest_timestamp, ref)
        if age > max_latency_minutes:
            findings.append(
                f"FAIL: data is {age:.0f} minutes old, over latency SLA "
                f"{max_latency_minutes} minutes"
            )
            hard_fail = True
        else:
            findings.append(
                f"OK: data freshness {age:.0f} minutes within SLA "
                f"{max_latency_minutes} minutes"
            )

    return BatchCheck(
        batch_id=batch_id,
        table=table,
        passed=not hard_fail,
        findings=findings,
        quarantined=hard_fail,
    )
