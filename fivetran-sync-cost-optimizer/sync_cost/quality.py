"""Data quality checks and PII governance for synced tables.

Quality checks run against the rows a sync just landed: completeness
(null share per column), uniqueness (duplicate keys), freshness (newest
row vs. now), and schema conformance (expected columns present). Each
check returns a pass/fail verdict with the measured value, so a failing
check names the problem instead of just failing.

Governance covers the PII side of the same tables: classify columns by
name pattern, mask values before they reach analysts (redact, partial
mask, deterministic hash), and enforce role-based access defined as code.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime

# ---------------------------------------------------------------- quality


@dataclass
class CheckResult:
    check: str
    column: str | None
    passed: bool
    measured: str
    detail: str

    def as_dict(self) -> dict:
        return {
            "check": self.check,
            "column": self.column,
            "passed": self.passed,
            "measured": self.measured,
            "detail": self.detail,
        }


def check_completeness(rows: list, column: str,
                       max_null_fraction: float = 0.05) -> CheckResult:
    """Share of nulls in a column must stay under the threshold."""
    if not rows:
        return CheckResult("completeness", column, False, "no rows",
                           "table is empty; completeness cannot be measured")
    nulls = sum(1 for r in rows if r.get(column) is None)
    fraction = nulls / len(rows)
    return CheckResult(
        "completeness", column, fraction <= max_null_fraction,
        f"{fraction:.1%} null ({nulls}/{len(rows)})",
        f"null share {fraction:.1%} vs. allowed {max_null_fraction:.1%}",
    )


def check_uniqueness(rows: list, column: str) -> CheckResult:
    """Key column must have no duplicates."""
    values = [r.get(column) for r in rows]
    dupes = len(values) - len(set(values))
    return CheckResult(
        "uniqueness", column, dupes == 0,
        f"{dupes} duplicate values in {len(values)} rows",
        "duplicate keys found" if dupes else "all keys unique",
    )


def check_freshness(rows: list, timestamp_column: str, now: datetime,
                    max_age_minutes: int = 1440) -> CheckResult:
    """Newest row must be younger than the freshness SLA."""
    stamps = [r.get(timestamp_column) for r in rows if r.get(timestamp_column)]
    if not stamps:
        return CheckResult("freshness", timestamp_column, False,
                           "no timestamps",
                           "no usable timestamps in the table")
    newest = max(datetime.fromisoformat(s) for s in stamps)
    age = int((now - newest).total_seconds() / 60)
    return CheckResult(
        "freshness", timestamp_column, age <= max_age_minutes,
        f"newest row is {age} minutes old",
        f"age {age} min vs. SLA {max_age_minutes} min",
    )


def check_schema(rows: list, expected_columns: list) -> CheckResult:
    """Every expected column must be present in the landed rows."""
    if not rows:
        return CheckResult("schema", None, False, "no rows",
                           "table is empty; schema cannot be checked")
    present = set(rows[0].keys())
    missing = [c for c in expected_columns if c not in present]
    return CheckResult(
        "schema", None, not missing,
        f"{len(expected_columns) - len(missing)}/{len(expected_columns)} "
        "expected columns present",
        f"missing columns: {', '.join(missing)}" if missing
        else "all expected columns present",
    )


def run_quality_checks(rows: list, spec: dict, now: datetime) -> list:
    """Run a spec of checks: {column: [rules]} plus schema/freshness keys."""
    results = []
    for column, rules in spec.get("completeness", {}).items():
        results.append(check_completeness(rows, column, rules))
    for column in spec.get("uniqueness", []):
        results.append(check_uniqueness(rows, column))
    if "freshness" in spec:
        fresh = spec["freshness"]
        results.append(check_freshness(rows, fresh["column"], now,
                                       fresh.get("max_age_minutes", 1440)))
    if "schema" in spec:
        results.append(check_schema(rows, spec["schema"]))
    return results


# -------------------------------------------------------------- governance

PII_PATTERNS = (
    ("email", re.compile(r"email|e_mail", re.I)),
    ("phone", re.compile(r"phone|mobile|tel\b", re.I)),
    ("ssn", re.compile(r"ssn|social_security", re.I)),
    ("person_name", re.compile(r"(^|_)name$|full_name|customer_name", re.I)),
    ("street_address", re.compile(r"address|street|zip|postal", re.I)),
    ("date_of_birth", re.compile(r"dob|date_of_birth|birth_date", re.I)),
    ("account_number", re.compile(r"account_number|account_no|card_number", re.I)),
)


def classify_columns(columns: list) -> dict:
    """Classify each column name; PII kinds named, the rest 'not_pii'."""
    out = {}
    for column in columns:
        kind = "not_pii"
        for label, pattern in PII_PATTERNS:
            if pattern.search(column):
                kind = label
                break
        out[column] = kind
    return out


def mask_value(value, method: str):
    """Mask one value: redact, partial (last 4), or deterministic hash."""
    if value is None:
        return None
    text = str(value)
    if method == "redact":
        return "***"
    if method == "partial":
        return "***" + text[-4:] if len(text) > 4 else "***"
    if method == "hash":
        return hashlib.sha256(text.encode()).hexdigest()[:16]
    raise ValueError(f"unknown masking method {method!r}")


@dataclass
class AccessPolicy:
    """Role-based access defined as code: role -> {table: [columns]}."""

    rules: dict = field(default_factory=dict)

    def can_read(self, role: str, table: str, column: str) -> bool:
        allowed = self.rules.get(role, {})
        if table not in allowed:
            return False
        columns = allowed[table]
        return columns == ["*"] or column in columns

    def as_dict(self) -> dict:
        return dict(self.rules)
