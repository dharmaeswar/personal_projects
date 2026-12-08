"""Tests for EDI 837/835 parsing and validation."""

import pytest

from rcm_billing.edi import EdiValidationError, parse_claim, parse_remittance


def valid_claim(**overrides):
    record = {
        "claim_id": "CLM-1",
        "member_id": "MBR-000123",
        "provider_id": "PROV-77",
        "payer_id": "PAYER-A",
        "service_date": "2026-11-20",
        "lines": [{"procedure_code": "99213", "units": 1, "charge_cents": 15000}],
    }
    record.update(overrides)
    return record


def test_parse_claim_happy_path():
    claim = parse_claim(valid_claim())
    assert claim.claim_id == "CLM-1"
    assert claim.total_charge_cents == 15000
    assert claim.idempotency_key == "claim-CLM-1"


def test_parse_claim_multiple_lines_sum():
    claim = parse_claim(valid_claim(lines=[
        {"procedure_code": "99214", "units": 2, "charge_cents": 10000},
        {"procedure_code": "80053", "units": 1, "charge_cents": 5000},
    ]))
    assert claim.total_charge_cents == 25000


def test_parse_claim_missing_member_id():
    with pytest.raises(EdiValidationError) as exc:
        parse_claim(valid_claim(member_id=""))
    assert any("member_id" in d for d in exc.value.defects)


def test_parse_claim_bad_member_id_format():
    with pytest.raises(EdiValidationError):
        parse_claim(valid_claim(member_id="12345"))


def test_parse_claim_future_service_date():
    with pytest.raises(EdiValidationError) as exc:
        parse_claim(valid_claim(service_date="2999-01-01"))
    assert any("future" in d for d in exc.value.defects)


def test_parse_claim_bad_procedure_code():
    with pytest.raises(EdiValidationError):
        parse_claim(valid_claim(lines=[{"procedure_code": "992", "units": 1, "charge_cents": 100}]))


def test_parse_claim_nonpositive_charge():
    with pytest.raises(EdiValidationError):
        parse_claim(valid_claim(lines=[{"procedure_code": "99213", "units": 1, "charge_cents": 0}]))


def test_parse_claim_empty_lines():
    with pytest.raises(EdiValidationError):
        parse_claim(valid_claim(lines=[]))


def test_parse_claim_collects_all_defects():
    with pytest.raises(EdiValidationError) as exc:
        parse_claim(valid_claim(member_id="", provider_id="", payer_id=""))
    assert len(exc.value.defects) >= 3


def test_parse_remittance_happy_path():
    rem = parse_remittance({"claim_id": "CLM-1", "paid_cents": 12000, "check_number": "CHK-1"})
    assert rem.paid_cents == 12000
    assert rem.denied is False


def test_parse_remittance_denied_must_pay_zero():
    with pytest.raises(EdiValidationError):
        parse_remittance({"claim_id": "CLM-1", "paid_cents": 100, "denied": True})


def test_parse_remittance_negative_paid():
    with pytest.raises(EdiValidationError):
        parse_remittance({"claim_id": "CLM-1", "paid_cents": -5})
