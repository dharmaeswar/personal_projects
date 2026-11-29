"""Data validation for on-device risk-signal records.

Checks a batch of signal events the way a data-quality pipeline would
before the data is used to evaluate a risk model: required fields present,
values in range, no duplicate event ids, and no drift against a baseline
batch (population stability index per numeric field).

Each check returns a small dict with a pass/fail verdict so a self-service
platform can show exactly which check failed and why.
"""

from __future__ import annotations

import math

REQUIRED_FIELDS = [
    "event_id",
    "device_model",
    "os_version",
    "channel",
    "merchant_category",
    "amount",
    "new_device",
    "night_transaction",
    "cross_border",
    "txn_velocity_1h",
    "risk_score",
    "is_fraud",
]

VALID_DEVICE_MODELS = {"phone-a", "phone-b", "phone-c", "tablet-a", "watch-a"}
VALID_CHANNELS = {"in-store", "in-app", "web"}


def check_completeness(events: list[dict]) -> dict:
    """Every event must carry every required field with a non-null value."""
    missing = 0
    for event in events:
        for field in REQUIRED_FIELDS:
            if field not in event or event[field] is None:
                missing += 1
                break
    return {
        "check": "completeness",
        "passed": missing == 0,
        "events_checked": len(events),
        "events_with_missing_fields": missing,
    }


def check_ranges(events: list[dict]) -> dict:
    """Numeric fields must sit inside their documented ranges."""
    violations = []
    for event in events:
        if not (0.0 <= event["risk_score"] <= 1.0):
            violations.append((event["event_id"], "risk_score out of [0, 1]"))
        if event["amount"] <= 0:
            violations.append((event["event_id"], "amount not positive"))
        if event["txn_velocity_1h"] < 1:
            violations.append((event["event_id"], "txn_velocity_1h below 1"))
        if event["device_model"] not in VALID_DEVICE_MODELS:
            violations.append((event["event_id"], "unknown device_model"))
        if event["channel"] not in VALID_CHANNELS:
            violations.append((event["event_id"], "unknown channel"))
    return {
        "check": "ranges",
        "passed": not violations,
        "events_checked": len(events),
        "violations": violations[:10],
        "violation_count": len(violations),
    }


def check_duplicates(events: list[dict]) -> dict:
    """Event ids must be unique: a duplicate id means a double-counted signal."""
    seen: set[str] = set()
    duplicates = 0
    for event in events:
        if event["event_id"] in seen:
            duplicates += 1
        seen.add(event["event_id"])
    return {
        "check": "duplicates",
        "passed": duplicates == 0,
        "events_checked": len(events),
        "duplicate_event_ids": duplicates,
    }


def _psi(expected: list[float], actual: list[float], bins: int = 10) -> float:
    """Population stability index between two samples of one numeric field."""
    lo = min(min(expected), min(actual))
    hi = max(max(expected), max(actual))
    if hi == lo:
        return 0.0
    width = (hi - lo) / bins
    psi = 0.0
    for b in range(bins):
        a, c = lo + b * width, lo + (b + 1) * width
        e_share = sum(1 for v in expected if a <= v < c or (b == bins - 1 and v == c)) / len(expected)
        a_share = sum(1 for v in actual if a <= v < c or (b == bins - 1 and v == c)) / len(actual)
        e_share = max(e_share, 0.0001)
        a_share = max(a_share, 0.0001)
        psi += (a_share - e_share) * math.log(a_share / e_share)
    return psi


def check_drift(baseline: list[dict], current: list[dict], psi_limit: float = 0.2) -> dict:
    """Flag numeric fields whose distribution moved too far from baseline."""
    drifted = {}
    for field in ("amount", "risk_score", "txn_velocity_1h"):
        psi = _psi([e[field] for e in baseline], [e[field] for e in current])
        drifted[field] = round(psi, 4)
    worst = max(drifted.values())
    return {
        "check": "drift",
        "passed": worst < psi_limit,
        "psi_by_field": drifted,
        "worst_psi": worst,
        "psi_limit": psi_limit,
    }


def run_all_checks(events: list[dict], baseline: list[dict] | None = None) -> list[dict]:
    """Run every data-quality check; include drift only when a baseline exists."""
    results = [
        check_completeness(events),
        check_ranges(events),
        check_duplicates(events),
    ]
    if baseline is not None:
        results.append(check_drift(baseline, events))
    return results


def quality_gate(results: list[dict]) -> bool:
    """True only when every data-quality check passed."""
    return all(r["passed"] for r in results)
