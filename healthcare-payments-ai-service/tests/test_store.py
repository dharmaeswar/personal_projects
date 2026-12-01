"""Tests for the Postgres-modeled claim store."""

from datetime import date

import pytest

from payments_ai.claims import Claim, ClaimValidationError
from payments_ai.store import ClaimStore


def make_claim(claim_id="CLM-0001", payer_id="PAYER-A", status="RECEIVED",
               **overrides):
    base = dict(
        member_id="MBR-100", provider_npi="1234567890",
        procedure_code="99213", diagnosis_code="M54.5",
        place_of_service="11", billed_amount=185.00,
        service_date=date(2026, 11, 3), submitted_date=date(2026, 11, 4),
    )
    base.update(overrides)
    return Claim(claim_id=claim_id, payer_id=payer_id, status=status, **base)


@pytest.fixture
def store():
    return ClaimStore()


def test_save_and_get_round_trip(store):
    claim = make_claim()
    store.save(claim)
    got = store.get("CLM-0001")
    assert got is not None
    assert got.member_id == "MBR-100"
    assert got.billed_amount == 185.00
    assert got.service_date == date(2026, 11, 3)


def test_get_missing_returns_none(store):
    assert store.get("CLM-9999") is None


def test_save_invalid_claim_raises(store):
    with pytest.raises(ClaimValidationError):
        store.save(make_claim(provider_npi="bad"))


def test_list_by_status_filters(store):
    store.save(make_claim("CLM-0001", status="RECEIVED"))
    store.save(make_claim("CLM-0002", status="PAID"))
    store.save(make_claim("CLM-0003", status="PAID", payer_id="PAYER-B"))
    paid = store.list_by_status("PAID")
    assert {c.claim_id for c in paid} == {"CLM-0002", "CLM-0003"}
    paid_a = store.list_by_status("PAID", payer_id="PAYER-A")
    assert [c.claim_id for c in paid_a] == ["CLM-0002"]


def test_count(store):
    assert store.count() == 0
    store.save(make_claim())
    assert store.count() == 1


def test_denial_rate_by_payer(store):
    store.save(make_claim("CLM-0001", status="PAID"))
    store.save(make_claim("CLM-0002", status="DENIED",
                          denial_reason="No auth"))
    store.save(make_claim("CLM-0003", status="DENIED",
                          denial_reason="No auth"))
    store.save(make_claim("CLM-0004", payer_id="PAYER-B", status="PAID"))
    rates = store.denial_rate_by_payer()
    assert rates["PAYER-A"] == pytest.approx(2 / 3)
    assert rates["PAYER-B"] == pytest.approx(0.0)


def test_denial_rate_ignores_undecided(store):
    store.save(make_claim("CLM-0001", status="RECEIVED"))
    assert store.denial_rate_by_payer() == {}
