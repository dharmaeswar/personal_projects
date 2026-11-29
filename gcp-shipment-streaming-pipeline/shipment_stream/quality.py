"""Data-quality checks and data SLIs (Great Expectations-style).

Each check is a named expectation over the loaded rows, returning a
``CheckResult`` with the failing rows attached — the same shape a Great
Expectations suite reports, so failures can be triaged instead of guessed
at. The two SLIs the posting names — freshness and completeness — are
computed over the same rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .cdc import ShipmentMaster
from .events import KNOWN_HUBS, SCAN_TYPES


@dataclass
class CheckResult:
    name: str
    passed: bool
    failed_rows: list[dict] = field(default_factory=list)
    detail: str = ""


def check_not_null(rows: list[dict], columns: tuple[str, ...]) -> CheckResult:
    failed = [r for r in rows if any(r.get(c) in (None, "") for c in columns)]
    return CheckResult(
        name="not_null",
        passed=not failed,
        failed_rows=failed,
        detail=f"{len(failed)} of {len(rows)} rows missing {columns}",
    )


def check_valid_values(rows: list[dict], column: str, allowed) -> CheckResult:
    failed = [r for r in rows if r.get(column) not in allowed]
    return CheckResult(
        name=f"valid_values:{column}",
        passed=not failed,
        failed_rows=failed,
        detail=f"{len(failed)} of {len(rows)} rows outside {sorted(allowed)}",
    )


def check_positive_weight(rows: list[dict]) -> CheckResult:
    failed = [r for r in rows if r.get("weight_kg") is not None and r["weight_kg"] <= 0]
    return CheckResult(
        name="weight_positive",
        passed=not failed,
        failed_rows=failed,
        detail=f"{len(failed)} rows with non-positive weight_kg",
    )


def check_shipment_exists(rows: list[dict], master: ShipmentMaster) -> CheckResult:
    failed = [r for r in rows if not master.exists(r["shipment_id"])]
    return CheckResult(
        name="shipment_exists_in_master",
        passed=not failed,
        failed_rows=failed,
        detail=f"{len(failed)} scans reference shipments missing from master",
    )


def check_no_duplicate_event_ids(rows: list[dict]) -> CheckResult:
    seen: set[str] = set()
    failed: list[dict] = []
    for r in rows:
        if r["event_id"] in seen:
            failed.append(r)
        seen.add(r["event_id"])
    return CheckResult(
        name="no_duplicate_event_ids",
        passed=not failed,
        failed_rows=failed,
        detail=f"{len(failed)} duplicate event_ids",
    )


def run_all_checks(rows: list[dict], master: ShipmentMaster) -> list[CheckResult]:
    """Run the full expectation suite over loaded rows."""
    return [
        check_not_null(rows, ("event_id", "shipment_id", "hub_code", "event_ts")),
        check_valid_values(rows, "scan_type", SCAN_TYPES),
        check_valid_values(rows, "hub_code", KNOWN_HUBS),
        check_positive_weight(rows),
        check_shipment_exists(rows, master),
        check_no_duplicate_event_ids(rows),
    ]


@dataclass
class SLIReport:
    freshness_minutes: float | None  # age of the newest event vs `now`
    completeness: float  # received / expected scans for the window
    received: int
    expected: int


def compute_slis(
    rows: list[dict], now: datetime, expected_per_hub_hour: dict[str, int]
) -> SLIReport:
    """Freshness = age of newest event; completeness = received / expected."""
    if rows:
        newest = max(datetime.fromisoformat(r["event_ts"]) for r in rows)
        freshness = (now - newest).total_seconds() / 60.0
    else:
        freshness = None
    received = len(rows)
    expected = sum(expected_per_hub_hour.values())
    completeness = (received / expected) if expected else 1.0
    return SLIReport(
        freshness_minutes=freshness,
        completeness=completeness,
        received=received,
        expected=expected,
    )
