"""Data-quality checks: validation patterns, required fields, quarantine."""

from __future__ import annotations

import re

from .models import QualityIssue, QualityReport, ValidationRule


def check_row(row: dict[str, str], row_no: int, rules: list[ValidationRule]) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    for rule in rules:
        value = row.get(rule.target_field, "")
        if rule.required and value == "":
            issues.append(QualityIssue(row=row_no, field=rule.target_field,
                                       issue="required field is empty", value=value))
            continue
        if value == "":
            continue
        if rule.pattern and not re.match(rule.pattern, value):
            issues.append(QualityIssue(row=row_no, field=rule.target_field,
                                       issue=f"value does not match pattern {rule.pattern}",
                                       value=value))
        if rule.allowed_values is not None and value not in rule.allowed_values:
            issues.append(QualityIssue(row=row_no, field=rule.target_field,
                                       issue=f"value not in allowed set {rule.allowed_values}",
                                       value=value))
    return issues


def run_quality_checks(
    dataset_id: str, rows: list[dict[str, str]], rules: list[ValidationRule]
) -> QualityReport:
    issues: list[QualityIssue] = []
    bad_rows: set[int] = set()
    for i, row in enumerate(rows):
        row_issues = check_row(row, i, rules)
        if row_issues:
            bad_rows.add(i)
            issues.extend(row_issues)
    return QualityReport(
        dataset_id=dataset_id,
        rows_checked=len(rows),
        rows_passed=len(rows) - len(bad_rows),
        rows_quarantined=len(bad_rows),
        issues=issues,
    )


def mask_pii(value: str, keep_last: int = 4) -> str:
    """Mask a PII value, keeping the last few characters visible."""
    if len(value) <= keep_last:
        return "*" * len(value)
    return "*" * (len(value) - keep_last) + value[-keep_last:]


def detect_pii_fields(headers: list[str]) -> list[str]:
    """Heuristic PII detection on column names (stand-in for the PII
    detection service in the real product)."""
    pii_tokens = {"ssn", "dob", "birth", "email", "phone", "name", "address", "member"}
    return [h for h in headers if any(t in h.lower() for t in pii_tokens)]
