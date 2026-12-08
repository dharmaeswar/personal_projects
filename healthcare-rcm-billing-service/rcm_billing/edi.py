"""EDI 837 / 835 handling: parse and validate claim and remittance records.

The records here are plain dicts shaped like the fields an 837 claim
submission and an 835 remittance carry (claim id, member, provider, payer,
service lines, paid amounts, adjustment reason codes). Real EDI files are
X12 segments; this module validates the same content rules — required
fields, sane dates, positive charges, known procedure codes — and reports
every defect instead of silently dropping a bad record.
"""

from __future__ import annotations

import re
from datetime import date

from .models import Claim, ClaimLine, ClaimStatus, RemittanceLine

PROCEDURE_CODE_RE = re.compile(r"^[A-Z0-9]{5}$")
MEMBER_ID_RE = re.compile(r"^MBR-\d{6}$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class EdiValidationError(ValueError):
    """Raised when an 837/835 record fails validation; carries all defects."""

    def __init__(self, defects: list[str]):
        self.defects = defects
        super().__init__("EDI validation failed: " + "; ".join(defects))


def parse_claim(record: dict) -> Claim:
    """Validate an 837-style claim record and build a Claim. Raises on defects."""
    defects: list[str] = []
    claim_id = str(record.get("claim_id") or "")
    if not claim_id:
        defects.append("claim_id is required")
    member_id = str(record.get("member_id") or "")
    if not MEMBER_ID_RE.match(member_id):
        defects.append(f"member_id {member_id!r} must look like MBR-000123")
    provider_id = str(record.get("provider_id") or "")
    if not provider_id:
        defects.append("provider_id is required")
    payer_id = str(record.get("payer_id") or "")
    if not payer_id:
        defects.append("payer_id is required")
    service_date = str(record.get("service_date") or "")
    if not ISO_DATE_RE.match(service_date):
        defects.append(f"service_date {service_date!r} must be ISO YYYY-MM-DD")
    else:
        try:
            parsed = date.fromisoformat(service_date)
            if parsed > date.today():
                defects.append(f"service_date {service_date} is in the future")
        except ValueError:
            defects.append(f"service_date {service_date!r} is not a real date")

    raw_lines = record.get("lines")
    lines: list[ClaimLine] = []
    if not isinstance(raw_lines, list) or not raw_lines:
        defects.append("lines must be a non-empty list")
    else:
        for i, raw in enumerate(raw_lines):
            code = str(raw.get("procedure_code") or "")
            if not PROCEDURE_CODE_RE.match(code):
                defects.append(f"lines[{i}].procedure_code {code!r} must be 5 alphanumerics")
            try:
                units = int(raw.get("units"))
            except (TypeError, ValueError):
                defects.append(f"lines[{i}].units must be an integer")
                continue
            try:
                charge = int(raw.get("charge_cents"))
            except (TypeError, ValueError):
                defects.append(f"lines[{i}].charge_cents must be an integer")
                continue
            if units <= 0:
                defects.append(f"lines[{i}].units must be positive, got {units}")
            if charge <= 0:
                defects.append(f"lines[{i}].charge_cents must be positive, got {charge}")
            lines.append(ClaimLine(procedure_code=code, units=units, charge_cents=charge))
    if defects:
        raise EdiValidationError(defects)
    return Claim(
        claim_id=claim_id,
        member_id=member_id,
        provider_id=provider_id,
        payer_id=payer_id,
        service_date=service_date,
        lines=lines,
        status=ClaimStatus.DRAFT,
        idempotency_key=str(record.get("idempotency_key") or f"claim-{claim_id}"),
    )


def parse_remittance(record: dict) -> RemittanceLine:
    """Validate an 835-style remittance line and build it. Raises on defects."""
    defects: list[str] = []
    claim_id = str(record.get("claim_id") or "")
    if not claim_id:
        defects.append("claim_id is required")
    try:
        paid = int(record.get("paid_cents"))
    except (TypeError, ValueError):
        defects.append("paid_cents must be an integer")
        paid = 0
    if paid < 0:
        defects.append(f"paid_cents must not be negative, got {paid}")
    denied = bool(record.get("denied", False))
    if denied and paid != 0:
        defects.append("a denied remittance line must pay 0 cents")
    if defects:
        raise EdiValidationError(defects)
    return RemittanceLine(
        claim_id=claim_id,
        paid_cents=paid,
        adjustment_reason=str(record.get("adjustment_reason") or ""),
        denied=denied,
        check_number=str(record.get("check_number") or ""),
    )
