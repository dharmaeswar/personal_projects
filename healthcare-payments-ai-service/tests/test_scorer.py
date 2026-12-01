"""Tests for the denial-risk scorer."""

from datetime import date, timedelta

from payments_ai.claims import Claim
from payments_ai.scorer import (
    risk_band,
    score_claim,
    score_features,
    top_drivers,
)


def make_claim(**overrides):
    base = dict(
        claim_id="CLM-0001", member_id="MBR-100", provider_npi="1234567890",
        payer_id="PAYER-A", procedure_code="99213", diagnosis_code="M54.5",
        place_of_service="11", billed_amount=185.00,
        service_date=date(2026, 11, 3), submitted_date=date(2026, 11, 4),
    )
    base.update(overrides)
    return Claim(**base)


def test_clean_claim_is_low_risk():
    probability, features = score_claim(make_claim())
    assert features == {}
    assert probability < 0.35
    assert risk_band(probability) == "LOW"


def test_missing_prior_auth_raises_risk():
    plain, _ = score_claim(make_claim(procedure_code="27447",
                                      diagnosis_code="M17.0",
                                      place_of_service="22",
                                      prior_auth=True))
    no_auth, features = score_claim(make_claim(
        procedure_code="27447", diagnosis_code="M17.0",
        place_of_service="22", prior_auth=False))
    assert "no_prior_auth" in features
    assert no_auth > plain


def test_prior_auth_removes_driver():
    _, features = score_claim(make_claim(
        procedure_code="27447", diagnosis_code="M17.0",
        place_of_service="22", prior_auth=True))
    assert "no_prior_auth" not in features


def test_high_amount_driver():
    _, features = score_claim(make_claim(billed_amount=8000.00))
    assert "high_amount" in features
    _, features = score_claim(make_claim(billed_amount=30000.00))
    assert "very_high_amount" in features


def test_late_filing_driver():
    claim = make_claim(
        service_date=date(2026, 10, 1),
        submitted_date=date(2026, 10, 1) + timedelta(days=45),
    )
    assert "late_filing" in score_features(claim)


def test_coding_mismatch_driver():
    # 93306 (echo) expects an I-chapter diagnosis; M54.5 is musculoskeletal.
    _, features = score_claim(make_claim(procedure_code="93306",
                                         diagnosis_code="M54.5"))
    assert "coding_mismatch" in features


def test_all_drivers_together_is_high_risk():
    probability, _ = score_claim(make_claim(
        procedure_code="27447", diagnosis_code="J45.9",
        place_of_service="11", billed_amount=30000.00,
        service_date=date(2026, 9, 1),
        submitted_date=date(2026, 10, 15), prior_auth=False))
    assert risk_band(probability) == "HIGH"


def test_scorer_is_deterministic():
    claim = make_claim(billed_amount=9000.00)
    assert score_claim(claim) == score_claim(claim)


def test_top_drivers_ordered_by_weight():
    features = {"late_filing": 0.9, "high_amount": 0.55,
                "no_prior_auth": 1.1}
    assert top_drivers(features) == ["no_prior_auth", "late_filing",
                                     "high_amount"]


def test_risk_band_boundaries():
    assert risk_band(0.10) == "LOW"
    assert risk_band(0.50) == "MEDIUM"
    assert risk_band(0.90) == "HIGH"
