"""Enterprise-application adapters.

Deterministic stand-ins for the enterprise systems a contact-center solution
integrates with — member records, claims, billing, and appointments. Each
adapter exposes the same interface a real API client would implement, so a
production deployment swaps the adapter for one that calls the real system
without touching the service or orchestration code. All records are seeded
synthetic data; no real members, claims, or PHI exist here.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Claim:
    claim_number: str
    member_id: str
    service: str
    service_date: str
    billed: float
    status: str  # received | in_review | approved | paid | denied
    paid_amount: float = 0.0


@dataclass(frozen=True)
class Bill:
    member_id: str
    premium_due: float
    due_date: str
    deductible_met: float
    deductible_total: float


@dataclass(frozen=True)
class Appointment:
    appointment_id: str
    member_id: str
    provider: str
    date: str
    time: str
    status: str  # scheduled | completed | cancelled


_SEEDED_CLAIMS: dict[str, Claim] = {
    "CLM-204118": Claim("CLM-204118", "M-1002451", "Annual wellness visit",
                        "2026-11-12", 185.00, "paid", 185.00),
    "CLM-204207": Claim("CLM-204207", "M-1002451", "Cardiology follow-up",
                        "2026-11-20", 420.00, "in_review"),
    "CLM-204330": Claim("CLM-204330", "M-1003778", "Physical therapy",
                        "2026-11-25", 310.00, "approved", 248.00),
    "CLM-204402": Claim("CLM-204402", "M-1005120", "Lab work — blood panel",
                        "2026-12-01", 96.50, "denied"),
}

_SEEDED_BILLS: dict[str, Bill] = {
    "M-1002451": Bill("M-1002451", 42.00, "2026-12-15", 650.00, 1000.00),
    "M-1003778": Bill("M-1003778", 0.00, "2026-12-15", 1000.00, 1000.00),
    "M-1005120": Bill("M-1005120", 18.50, "2026-12-20", 120.00, 500.00),
}

_SEEDED_APPOINTMENTS: dict[str, Appointment] = {
    "APT-771": Appointment("APT-771", "M-1002451", "Dr. Rivera — Cardiology",
                           "2026-12-18", "10:30", "scheduled"),
    "APT-802": Appointment("APT-802", "M-1003778", "Dr. Chen — Primary care",
                           "2026-12-11", "14:00", "scheduled"),
}

# Coverage answers a CX agent gives from the plan handbook (seeded, not a
# real plan document).
_COVERAGE_ANSWERS: dict[str, str] = {
    "physical therapy": "Physical therapy is covered when your doctor orders "
                        "it — 20 visits per year, $25 copay per visit.",
    "cardiology": "Cardiology visits are covered in-network with a $35 copay; "
                  "a referral from your primary care doctor is required.",
    "prescription": "Most prescriptions are covered with a $10 generic / "
                    "$35 brand copay at in-network pharmacies.",
}


class EnterpriseError(Exception):
    """Raised when an enterprise lookup fails (not found, wrong member)."""


class EnterpriseClient:
    """Read access to the seeded enterprise records."""

    def __init__(self, claims=None, bills=None, appointments=None) -> None:
        self._claims = dict(_SEEDED_CLAIMS if claims is None else claims)
        self._bills = dict(_SEEDED_BILLS if bills is None else bills)
        self._appointments = dict(
            _SEEDED_APPOINTMENTS if appointments is None else appointments)

    def get_claim(self, claim_number: str, member_id: str) -> Claim:
        claim = self._claims.get(claim_number.strip().upper())
        if claim is None or claim.member_id != member_id:
            raise EnterpriseError(
                f"No claim {claim_number} was found for this member.")
        return claim

    def list_claims(self, member_id: str) -> list[Claim]:
        return [c for c in self._claims.values() if c.member_id == member_id]

    def get_bill(self, member_id: str) -> Bill:
        bill = self._bills.get(member_id)
        if bill is None:
            raise EnterpriseError("No billing record was found for this member.")
        return bill

    def get_appointment(self, appointment_id: str, member_id: str) -> Appointment:
        appt = self._appointments.get(appointment_id.strip().upper())
        if appt is None or appt.member_id != member_id:
            raise EnterpriseError(
                f"No appointment {appointment_id} was found for this member.")
        return appt

    def list_appointments(self, member_id: str) -> list[Appointment]:
        return [a for a in self._appointments.values()
                if a.member_id == member_id and a.status == "scheduled"]

    def coverage_answer(self, topic: str) -> str | None:
        lowered = topic.lower()
        for key, answer in _COVERAGE_ANSWERS.items():
            if key in lowered:
                return answer
        return None
