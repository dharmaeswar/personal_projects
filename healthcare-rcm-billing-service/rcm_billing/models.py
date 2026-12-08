"""Domain models for the RCM billing service.

A claim is the EDI 837 side (what a provider bills a payer). A remittance
line is the EDI 835 side (what the payer actually paid, per claim). An
invoice is the patient/provider statement side, priced off a fee schedule.
Amounts are integer cents so money arithmetic never floats.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ClaimStatus(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    PAID_IN_FULL = "paid_in_full"
    UNDERPAID = "underpaid"
    DENIED = "denied"
    REJECTED = "rejected"


@dataclass
class ClaimLine:
    """One service line on an 837 claim: a procedure code and a charge."""

    procedure_code: str
    units: int
    charge_cents: int


@dataclass
class Claim:
    claim_id: str
    member_id: str  # opaque synthetic id, e.g. "MBR-000123"; masked on output
    provider_id: str
    payer_id: str
    service_date: str  # ISO date, e.g. "2026-11-20"
    lines: list[ClaimLine] = field(default_factory=list)
    status: ClaimStatus = ClaimStatus.DRAFT
    idempotency_key: str = ""

    @property
    def total_charge_cents(self) -> int:
        return sum(line.charge_cents * line.units for line in self.lines)


@dataclass
class RemittanceLine:
    """One 835 payment line: what the payer paid (or denied) for a claim."""

    claim_id: str
    paid_cents: int
    adjustment_reason: str = ""  # e.g. "PR-1 deductible", "CO-45 charge exceeds fee schedule"
    denied: bool = False
    check_number: str = ""


@dataclass
class FeeScheduleEntry:
    procedure_code: str
    payer_id: str
    allowed_cents: int  # contracted allowed amount per unit


@dataclass
class Invoice:
    invoice_id: str
    claim_id: str
    member_id: str
    billed_cents: int
    allowed_cents: int
    paid_cents: int
    patient_responsibility_cents: int
    statement_type: str = "patient"  # "patient" or "provider"
