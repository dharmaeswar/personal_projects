"""Fee-schedule invoicing: price claims and build patient/provider statements.

The allowed amount for a procedure comes from the payer's fee schedule
(contracted rate per unit). Patient responsibility is what is left after
the payer's allowed amount and actual payment: billed minus allowed is the
contractual write-off, allowed minus paid is what the patient (or the
provider, on a provider statement) still owes. Nothing is invented: a
procedure with no fee-schedule entry is reported as unpriced instead of
being priced at a guessed rate.
"""

from __future__ import annotations

from .models import Claim, FeeScheduleEntry, Invoice


class UnpricedProcedureError(ValueError):
    def __init__(self, procedure_code: str, payer_id: str):
        super().__init__(f"no fee-schedule entry for {procedure_code} with payer {payer_id}")
        self.procedure_code = procedure_code
        self.payer_id = payer_id


def allowed_amount(claim: Claim, fee_schedule: list[FeeScheduleEntry]) -> int:
    """Contracted allowed amount for a claim, in cents. Raises if unpriced."""
    schedule = {(e.procedure_code, e.payer_id): e.allowed_cents for e in fee_schedule}
    total = 0
    for line in claim.lines:
        key = (line.procedure_code, claim.payer_id)
        if key not in schedule:
            raise UnpricedProcedureError(line.procedure_code, claim.payer_id)
        total += schedule[key] * line.units
    return total


def build_invoice(
    claim: Claim,
    fee_schedule: list[FeeScheduleEntry],
    paid_cents: int,
    invoice_id: str,
    statement_type: str = "patient",
) -> Invoice:
    allowed = allowed_amount(claim, fee_schedule)
    patient_owes = max(0, allowed - paid_cents)
    return Invoice(
        invoice_id=invoice_id,
        claim_id=claim.claim_id,
        member_id=claim.member_id,
        billed_cents=claim.total_charge_cents,
        allowed_cents=allowed,
        paid_cents=paid_cents,
        patient_responsibility_cents=patient_owes,
        statement_type=statement_type,
    )
