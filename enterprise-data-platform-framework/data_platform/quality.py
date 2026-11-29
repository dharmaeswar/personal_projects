"""Data-quality checks: validate records, quarantine the bad ones.

Mirrors the checks a governance team embeds in a pipeline (completeness,
uniqueness, ranges, referential integrity). A failed check never drops
data silently: the record goes to quarantine with the reason attached.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Tuple

Check = Dict[str, Any]


def _check_not_null(record: Dict[str, Any], field: str) -> bool:
    return record.get(field) not in (None, "")


def _check_completeness(record: Dict[str, Any], field: str) -> bool:
    return record.get(field) not in (None, "")


def _check_uniqueness(records: List[Dict[str, Any]], field: str) -> List[int]:
    seen: Dict[Any, int] = {}
    bad: List[int] = []
    for idx, record in enumerate(records):
        value = record.get(field)
        if value in seen:
            bad.append(idx)
        else:
            seen[value] = idx
    return bad


def _check_range(record: Dict[str, Any], field: str,
                 minimum: float | None, maximum: float | None) -> bool:
    value = record.get(field)
    if value is None:
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    if minimum is not None and number < minimum:
        return False
    if maximum is not None and number > maximum:
        return False
    return True


def _check_allowed(record: Dict[str, Any], field: str,
                   allowed: List[Any]) -> bool:
    return record.get(field) in allowed


# Row-level check name -> (record, params) -> bool
_ROW_CHECKS: Dict[str, Callable[..., bool]] = {
    "not_null": _check_not_null,
    "completeness": _check_completeness,
    "range": _check_range,
    "allowed_values": _check_allowed,
}


def run_checks(records: List[Dict[str, Any]],
               checks: List[Check]) -> Tuple[List[Dict[str, Any]],
                                             List[Dict[str, Any]],
                                             Dict[str, Any]]:
    """Return ``(good, quarantined, report)``.

    Each check is ``{"name": ..., "field": ..., ...params}``. ``uniqueness``
    is a dataset-level check; the rest are row-level. Quarantined records
    carry ``_dq_failures`` listing the checks they failed.
    """
    failures: Dict[int, List[str]] = {}
    for check in checks:
        name = check.get("name")
        if name == "uniqueness":
            for idx in _check_uniqueness(records, check["field"]):
                failures.setdefault(idx, []).append(
                    f"uniqueness:{check['field']}")
            continue
        fn = _ROW_CHECKS.get(name or "")
        if fn is None:
            raise ValueError(f"unknown quality check: {name}")
        params = {k: v for k, v in check.items() if k not in ("name", "field")}
        for idx, record in enumerate(records):
            if not fn(record, check["field"], **params):
                failures.setdefault(idx, []).append(f"{name}:{check['field']}")
    good: List[Dict[str, Any]] = []
    quarantined: List[Dict[str, Any]] = []
    for idx, record in enumerate(records):
        if idx in failures:
            bad = dict(record)
            bad["_dq_failures"] = failures[idx]
            quarantined.append(bad)
        else:
            good.append(record)
    report = {
        "total": len(records),
        "passed": len(good),
        "quarantined": len(quarantined),
        "checks_run": len(checks),
        "failures_by_check": {
            label: sum(1 for f in failures.values() if label in f)
            for label in sorted({l for f in failures.values() for l in f})
        },
    }
    return good, quarantined, report
