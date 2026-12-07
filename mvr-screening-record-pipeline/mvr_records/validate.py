"""Data-quality validation for canonical screening records.

A record that fails validation is quarantined with a reason, never dropped
silently and never delivered to a customer report. Quarantine reasons are
plain words so operations can fix the source data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from .normalize import CanonicalRecord

LICENSE_RE = re.compile(r"^[A-Z0-9]{6,12}$")

STALE_DELAY_DAYS = 7  # records arriving later than this are flagged stale


@dataclass
class QuarantineEntry:
    fingerprint: str
    license_number: str
    provider: str
    reason: str


def validate(rec: CanonicalRecord, today: date | None = None) -> list[str]:
    """Return the list of validation problems; empty means the record is good."""
    today = today or date.today()
    problems: list[str] = []
    if not rec.license_number or not LICENSE_RE.match(rec.license_number):
        problems.append("license number missing or malformed")
    if not rec.driver_name:
        problems.append("driver name missing")
    if rec.date_of_birth is None:
        problems.append("date of birth missing or unparseable")
    elif rec.date_of_birth > today:
        problems.append("date of birth is in the future")
    if rec.violation_category is None:
        problems.append(f"unknown violation code {rec.violation_code}")
    if rec.violation_date is None:
        problems.append("violation date missing or unparseable")
    elif rec.violation_date > today:
        problems.append("violation date is in the future")
    if rec.received_delay_days > STALE_DELAY_DAYS:
        problems.append(
            f"record arrived {rec.received_delay_days} days late (stale feed)"
        )
    return problems


def quarantine(rec: CanonicalRecord, problems: list[str]) -> QuarantineEntry:
    return QuarantineEntry(
        fingerprint=rec.fingerprint,
        license_number=rec.license_number,
        provider=rec.provider,
        reason="; ".join(problems),
    )
