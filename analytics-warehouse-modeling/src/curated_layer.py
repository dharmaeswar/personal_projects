"""Curated data layer for line-of-business analytics and BI.

Added Dec 11, 2026 for the Ally Analyst - Data Management role
(R2601536): a centralized warehouse needs a curated layer each line
of business can use directly. This module homogenizes raw account
records from two source shapes (core-banking style and card style)
into one conformed schema, runs data-quality checks, quarantines bad
rows with named reasons, and builds a curated monthly mart. All data
is synthetic; no real bank data is used.
"""
from __future__ import annotations

from dataclasses import dataclass, field

CONFORMED_FIELDS = ("account_id", "line_of_business", "balance", "as_of")


@dataclass
class CuratedResult:
    rows: list[dict] = field(default_factory=list)
    quarantine: list[dict] = field(default_factory=list)

    @property
    def quality_score(self) -> float:
        total = len(self.rows) + len(self.quarantine)
        return round(len(self.rows) / total, 4) if total else 1.0


def homogenize(records: list[dict]) -> list[dict]:
    """Map two source shapes onto the conformed schema."""
    out = []
    for r in records:
        if "acct" in r:  # core-banking shape
            out.append({
                "account_id": str(r["acct"]).strip(),
                "line_of_business": str(r.get("lob", "")).strip().lower(),
                "balance": r.get("bal"),
                "as_of": r.get("dt"),
            })
        else:  # card shape
            out.append({
                "account_id": str(r.get("accountId", "")).strip(),
                "line_of_business": str(r.get("businessLine", "")).strip().lower(),
                "balance": r.get("currentBalance"),
                "as_of": r.get("snapshotDate"),
            })
    return out


def curate(records: list[dict]) -> CuratedResult:
    """Homogenize, quality-check, and split good rows from quarantine."""
    result = CuratedResult()
    seen: set[tuple] = set()
    for row in homogenize(records):
        reasons = []
        if not row["account_id"]:
            reasons.append("missing_account_id")
        if not row["line_of_business"]:
            reasons.append("missing_line_of_business")
        if row["balance"] is None:
            reasons.append("missing_balance")
        elif not isinstance(row["balance"], (int, float)) or row["balance"] < 0:
            reasons.append("invalid_balance")
        if not row["as_of"]:
            reasons.append("missing_as_of")
        key = (row["account_id"], row["as_of"])
        if not reasons and key in seen:
            reasons.append("duplicate_account_snapshot")
        if reasons:
            result.quarantine.append({**row, "reasons": reasons})
        else:
            seen.add(key)
            result.rows.append({**row, "balance": round(float(row["balance"]), 2)})
    return result


def monthly_mart(rows: list[dict]) -> list[dict]:
    """Curated mart: accounts and balance by line of business and month."""
    agg: dict[tuple, dict] = {}
    for r in rows:
        month = str(r["as_of"])[:7]
        key = (month, r["line_of_business"])
        bucket = agg.setdefault(key, {
            "month": month, "line_of_business": r["line_of_business"],
            "accounts": 0, "total_balance": 0.0,
        })
        bucket["accounts"] += 1
        bucket["total_balance"] = round(bucket["total_balance"] + r["balance"], 2)
    return [agg[k] for k in sorted(agg)]


CURATED_MART_SQL = """
-- Curated layer mart (ANSI SQL; runs on Oracle / Snowflake-style warehouses)
CREATE TABLE curated_lob_monthly AS
SELECT SUBSTR(as_of, 1, 7)        AS month,
       line_of_business,
       COUNT(*)                   AS accounts,
       SUM(balance)               AS total_balance
FROM curated_accounts
GROUP BY SUBSTR(as_of, 1, 7), line_of_business;
""".strip()
