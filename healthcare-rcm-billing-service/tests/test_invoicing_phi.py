"""Tests for fee-schedule invoicing and PHI masking / audit."""

import pytest

from rcm_billing.edi import parse_claim
from rcm_billing.invoicing import UnpricedProcedureError, allowed_amount, build_invoice
from rcm_billing.models import FeeScheduleEntry
from rcm_billing.phi import AuditLog, mask_member_id

SCHEDULE = [
    FeeScheduleEntry(procedure_code="99213", payer_id="PAYER-A", allowed_cents=12500),
    FeeScheduleEntry(procedure_code="99214", payer_id="PAYER-A", allowed_cents=18000),
]


def make_claim():
    return parse_claim({
        "claim_id": "CLM-1",
        "member_id": "MBR-000123",
        "provider_id": "PROV-77",
        "payer_id": "PAYER-A",
        "service_date": "2026-11-20",
        "lines": [{"procedure_code": "99213", "units": 1, "charge_cents": 15000}],
    })


def test_allowed_amount_from_fee_schedule():
    assert allowed_amount(make_claim(), SCHEDULE) == 12500


def test_allowed_amount_scales_with_units():
    claim = parse_claim({
        "claim_id": "CLM-1", "member_id": "MBR-000123", "provider_id": "PROV-77",
        "payer_id": "PAYER-A", "service_date": "2026-11-20",
        "lines": [{"procedure_code": "99213", "units": 2, "charge_cents": 15000}],
    })
    assert allowed_amount(claim, SCHEDULE) == 25000


def test_unpriced_procedure_raises_not_guessed():
    with pytest.raises(UnpricedProcedureError):
        allowed_amount(make_claim(), [FeeScheduleEntry(
            procedure_code="99214", payer_id="PAYER-A", allowed_cents=18000)])


def test_invoice_patient_responsibility_is_allowed_minus_paid():
    invoice = build_invoice(make_claim(), SCHEDULE, paid_cents=10000, invoice_id="INV-1")
    assert invoice.billed_cents == 15000
    assert invoice.allowed_cents == 12500
    assert invoice.patient_responsibility_cents == 2500  # 12500 allowed - 10000 paid


def test_invoice_zero_responsibility_when_paid_in_full():
    invoice = build_invoice(make_claim(), SCHEDULE, paid_cents=12500, invoice_id="INV-1")
    assert invoice.patient_responsibility_cents == 0


def test_invoice_overpayment_never_goes_negative():
    invoice = build_invoice(make_claim(), SCHEDULE, paid_cents=20000, invoice_id="INV-1")
    assert invoice.patient_responsibility_cents == 0


def test_mask_member_id_shows_last_four_only():
    assert mask_member_id("MBR-000123") == "***0123"
    assert "MBR-000123" not in mask_member_id("MBR-000123")


def test_mask_short_id():
    assert mask_member_id("AB") == "****"


def test_audit_log_is_append_only():
    log = AuditLog()
    log.record("billing-api", "claim.submitted", "CLM-1")
    log.record("payer-feed", "remittance.posted", "CLM-1")
    entries = log.entries()
    assert len(entries) == 2
    assert entries[0].action == "claim.submitted"
    assert entries[1].actor == "payer-feed"
    entries.append("tamper")  # mutating the returned copy must not touch the log
    assert len(log.entries()) == 2
