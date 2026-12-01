"""Tests for claim validation."""

from datetime import date

import pytest

from payments_ai.claims import Claim, ClaimValidationError, check_claim, validate_claim


def make_claim(**overrides):
    base = dict(
        claim_id="CLM-0001", member_id="MBR-100", provider_npi="1234567890",
        payer_id="PAYER-A", procedure_code="99213", diagnosis_code="M54.5",
        place_of_service="11", billed_amount=185.00,
        service_date=date(2026, 11, 3), submitted_date=date(2026, 11, 4),
    )
    base.update(overrides)
    return Claim(**base)


def test_valid_claim_has_no_problems():
    assert validate_claim(make_claim()) == []


def test_bad_npi_flagged():
    problems = validate_claim(make_claim(provider_npi="123"))
    assert any("provider_npi" in p for p in problems)


def test_negative_amount_flagged():
    assert any("billed_amount" in p
               for p in validate_claim(make_claim(billed_amount=-5.0)))


def test_submitted_before_service_flagged():
    claim = make_claim(service_date=date(2026, 11, 4),
                       submitted_date=date(2026, 11, 3))
    assert any("submitted_date" in p for p in validate_claim(claim))


def test_denied_without_reason_flagged():
    claim = make_claim(status="DENIED")
    assert any("denial_reason" in p for p in validate_claim(claim))


def test_unknown_place_of_service_flagged():
    assert any("place_of_service" in p
               for p in validate_claim(make_claim(place_of_service="99")))


def test_check_claim_raises():
    with pytest.raises(ClaimValidationError):
        check_claim(make_claim(billed_amount=0))
