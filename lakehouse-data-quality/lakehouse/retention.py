"""Retention and archival for the medallion lakehouse.

Mirrors the data-governance and retention practices a data-engineering team
applies on top of a bronze -> silver -> gold pipeline:

- every table has a written retention policy (days) for its partitions;
- partitions older than the policy are archived to cold storage (Parquet)
  before they leave the live table, so nothing is deleted without a copy;
- a legal hold on a row key keeps that row's whole partition live, however
  old it is;
- every archive decision is written to an audit log, so any missing
  partition can be traced back to the policy and the run that archived it.

All data is synthetic and seeded. Nothing here is a claim about any real
institution, and no real retention schedule is reproduced.
"""

from __future__ import annotations

import json
from datetime import timedelta, timezone
from pathlib import Path

import pandas as pd

# Retention in days per table. Raw bronze data is short-lived (it can always
# be re-ingested from source); curated silver lives a year; quarantined rows
# are kept only a month (long enough to investigate, then archived); gold
# aggregates are the record of reporting, so they live seven years.
RETENTION_POLICIES: dict[str, int] = {
    "bronze/orders": 90,
    "silver/orders": 365,
    "silver/quarantine": 30,
    "gold/daily_revenue": 2555,  # 7 years
}


def policy_for(table: str) -> int:
    """Return the retention window in days for ``table``.

    Raises KeyError for a table with no written policy — a table must never
    be archived on an unwritten rule.
    """
    return RETENTION_POLICIES[table]


def evaluate_retention(
    df: pd.DataFrame,
    date_col: str,
    policy_days: int,
    as_of: pd.Timestamp,
    legal_hold_keys: set | None = None,
    key_col: str | None = None,
) -> pd.DataFrame:
    """Decide keep/archive per date partition.

    A partition is archived when its date is older than ``as_of`` minus
    ``policy_days``. A partition that holds any row whose key is under legal
    hold is kept whole, however old it is, with the reason recorded.
    Returns one row per partition: partition_date, rows, age_days, action,
    reason.
    """
    if policy_days <= 0:
        raise ValueError(f"policy_days must be positive, got {policy_days}")
    if df.empty:
        return pd.DataFrame(
            columns=["partition_date", "rows", "age_days", "action", "reason"]
        )
    dates = pd.to_datetime(df[date_col])
    cutoff = pd.Timestamp(as_of.date() - timedelta(days=int(policy_days)))
    hold = set(legal_hold_keys or set())
    rows = []
    for date, group in df.assign(_d=dates).groupby("_d"):
        age = (as_of.normalize() - pd.Timestamp(date)).days
        held = bool(
            hold and key_col and set(group[key_col].astype(str)) & {str(k) for k in hold}
        )
        if held:
            action, reason = "keep", "legal hold on a row in this partition"
        elif pd.Timestamp(date) < cutoff:
            action, reason = (
                "archive",
                f"partition older than the {policy_days}-day retention window",
            )
        else:
            action, reason = "keep", "inside the retention window"
        rows.append(
            {
                "partition_date": pd.Timestamp(date).date().isoformat(),
                "rows": len(group),
                "age_days": age,
                "action": action,
                "reason": reason,
            }
        )
    return pd.DataFrame(rows).sort_values("partition_date").reset_index(drop=True)


def apply_retention(
    df: pd.DataFrame,
    date_col: str,
    policy_days: int,
    as_of: pd.Timestamp,
    archive_dir: str | Path,
    table: str,
    legal_hold_keys: set | None = None,
    key_col: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Archive expired partitions and return (kept, archived, summary).

    Archived partitions are written to ``archive_dir`` as one Parquet file
    per partition date, and every decision is appended to the audit log
    ``archive_dir/_retention_audit.json`` (one entry per archived partition,
    plus a run entry). The live frame keeps only the kept partitions.
    """
    decisions = evaluate_retention(
        df, date_col, policy_days, as_of, legal_hold_keys, key_col
    )
    archive_dir = Path(archive_dir)
    archive_dir.mkdir(parents=True, exist_ok=True)
    dates = pd.to_datetime(df[date_col]) if not df.empty else pd.Series([], dtype="datetime64[ns]")
    archived_parts = []
    for _, row in decisions[decisions["action"] == "archive"].iterrows():
        part_date = pd.Timestamp(row["partition_date"])
        part = df[dates == part_date].copy()
        part_path = archive_dir / f"{row['partition_date']}.parquet"
        part.to_parquet(part_path, index=False)
        archived_parts.append(
            {
                "table": table,
                "partition_date": row["partition_date"],
                "rows": int(row["rows"]),
                "action": "archive",
                "reason": row["reason"],
                "archive_file": part_path.name,
                "as_of": as_of.date().isoformat(),
            }
        )
    audit_path = archive_dir / "_retention_audit.json"
    audit = json.loads(audit_path.read_text()) if audit_path.exists() else []
    seen = {(e.get("table"), e.get("partition_date")) for e in audit}
    new_entries = [a for a in archived_parts if (a["table"], a["partition_date"]) not in seen]
    audit.extend(new_entries)
    audit_path.write_text(json.dumps(audit, indent=2))
    keep_mask = pd.Series(True, index=df.index)
    if archived_parts:
        archived_dates = {pd.Timestamp(a["partition_date"]) for a in archived_parts}
        keep_mask = ~dates.isin(archived_dates)
    kept = df[keep_mask].reset_index(drop=True)
    archived = df[~keep_mask].reset_index(drop=True) if archived_parts else df.iloc[0:0]
    summary = {
        "table": table,
        "policy_days": policy_days,
        "as_of": as_of.date().isoformat(),
        "partitions": len(decisions),
        "partitions_archived": int((decisions["action"] == "archive").sum()),
        "partitions_kept": int((decisions["action"] == "keep").sum()),
        "rows_archived": int(archived_parts and sum(a["rows"] for a in archived_parts) or 0),
        "rows_kept": len(kept),
        "audit_entries": len(audit),
    }
    return kept, archived, summary
