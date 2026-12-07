"""Normalize raw provider records into one canonical screening record.

Providers disagree on formats; the canonical record does not. License
numbers are upper-cased with spaces stripped, names are title-cased,
dates accept MM/DD/YYYY and ISO, violation codes map to canonical
categories, and status words map to CLEAR / REVIEW / FLAGGED.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from .providers import ProviderRecord

# Provider violation codes -> canonical category. Unknown codes stay unknown
# and are quarantined by the validator, never silently mapped.
VIOLATION_CATEGORIES = {
    "SPD-15": "SPEEDING",
    "SPD15": "SPEEDING",
    "SPD-25": "SPEEDING",
    "SPD25": "SPEEDING",
    "DUI-1": "DUI",
    "DUI1": "DUI",
    "DUI-2": "DUI",
    "SUS-30": "SUSPENSION",
    "SUS30": "SUSPENSION",
    "SUS-90": "SUSPENSION",
    "ACC-01": "ACCIDENT",
    "ACC01": "ACCIDENT",
}

# Provider status words -> canonical status.
STATUS_MAP = {
    "ACTIVE": "CLEAR",
    "VALID": "CLEAR",
    "CLEAR": "CLEAR",
    "SUSPENDED": "FLAGGED",
    "REVOKED": "FLAGGED",
    "FLAGGED": "FLAGGED",
    "PENDING": "REVIEW",
    "REVIEW": "REVIEW",
}

DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%d-%b-%Y")


@dataclass
class CanonicalRecord:
    license_number: str
    driver_name: str
    date_of_birth: date | None
    violation_code: str
    violation_category: str | None
    violation_date: date | None
    status: str
    provider: str
    received_delay_days: int
    fingerprint: str  # license + category/code + date: dedupe key

    def to_dict(self) -> dict:
        return {
            "license_number": self.license_number,
            "driver_name": self.driver_name,
            "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
            "violation_code": self.violation_code,
            "violation_category": self.violation_category,
            "violation_date": self.violation_date.isoformat() if self.violation_date else None,
            "status": self.status,
            "provider": self.provider,
            "received_delay_days": self.received_delay_days,
        }


def parse_date(raw: str) -> date | None:
    """Parse MM/DD/YYYY, ISO, or DD-Mon-YYYY; empty/unknown -> None."""
    raw = (raw or "").strip()
    if not raw:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def normalize_license(raw: str) -> str:
    return (raw or "").replace(" ", "").replace("-", "").upper().strip()


def normalize_name(raw: str) -> str:
    return " ".join(w.capitalize() for w in (raw or "").split())


def normalize(raw: ProviderRecord) -> CanonicalRecord:
    code = (raw.violation_code or "").replace(" ", "").upper()
    category = VIOLATION_CATEGORIES.get(code)
    status = STATUS_MAP.get((raw.status or "").strip().upper(), "REVIEW")
    vdate = parse_date(raw.violation_date)
    license_number = normalize_license(raw.license_number)
    fingerprint = "|".join([
        license_number,
        category or code,
        vdate.isoformat() if vdate else "",
    ])
    return CanonicalRecord(
        license_number=license_number,
        driver_name=normalize_name(raw.driver_name),
        date_of_birth=parse_date(raw.date_of_birth),
        violation_code=code,
        violation_category=category,
        violation_date=vdate,
        status=status,
        provider=raw.provider,
        received_delay_days=raw.received_delay_days,
        fingerprint=fingerprint,
    )
