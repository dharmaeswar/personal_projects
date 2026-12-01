"""Claim model and validation for the healthcare-payments AI service.

A claim is the unit this service moves through the revenue cycle: a provider
bills a payer for a procedure, the payer adjudicates it, and the service
scores denial risk and explains the outcome. All data here is synthetic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

VALID_STATUSES = ("RECEIVED", "PENDING", "PAID", "DENIED", "APPEALED")
VALID_PLACE_OF_SERVICE = ("11", "21", "22", "23", "24", "81")


@dataclass
class Claim:
    """One healthcare claim. Amounts are in US dollars."""

    claim_id: str
    member_id: str
    provider_npi: str
    payer_id: str
    procedure_code: str  # CPT code, e.g. "99213"
    diagnosis_code: str  # ICD-10 code, e.g. "M54.5"
    place_of_service: str
    billed_amount: float
    service_date: date
    submitted_date: date
    prior_auth: bool = False
    status: str = "RECEIVED"
    denial_reason: str | None = None
    denial_risk: float | None = None
    tags: list[str] = field(default_factory=list)


class ClaimValidationError(ValueError):
    """Raised when a claim fails validation."""


def validate_claim(claim: Claim) -> list[str]:
    """Return a list of validation problems; empty means the claim is valid."""
    problems: list[str] = []
    if not claim.claim_id.strip():
        problems.append("claim_id is empty")
    if not claim.member_id.strip():
        problems.append("member_id is empty")
    if len(claim.provider_npi) != 10 or not claim.provider_npi.isdigit():
        problems.append("provider_npi must be a 10-digit number")
    if not claim.procedure_code.strip():
        problems.append("procedure_code is empty")
    if not claim.diagnosis_code.strip():
        problems.append("diagnosis_code is empty")
    if claim.place_of_service not in VALID_PLACE_OF_SERVICE:
        problems.append(
            f"place_of_service {claim.place_of_service!r} is not a known code"
        )
    if claim.billed_amount <= 0:
        problems.append("billed_amount must be greater than zero")
    if claim.submitted_date < claim.service_date:
        problems.append("submitted_date is before service_date")
    if claim.status not in VALID_STATUSES:
        problems.append(f"status {claim.status!r} is not a known status")
    if claim.status == "DENIED" and not claim.denial_reason:
        problems.append("a DENIED claim needs a denial_reason")
    return problems


def check_claim(claim: Claim) -> None:
    """Raise ClaimValidationError if the claim is invalid."""
    problems = validate_claim(claim)
    if problems:
        raise ClaimValidationError("; ".join(problems))
