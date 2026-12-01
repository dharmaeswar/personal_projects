"""Tests for the LLM-style explanation generator and evaluator."""

from datetime import date

from payments_ai.claims import Claim
from payments_ai.explainer import (
    consistency_check,
    evaluate_explanation,
    generate_explanation,
)


def make_claim(**overrides):
    base = dict(
        claim_id="CLM-0001", member_id="MBR-100", provider_npi="1234567890",
        payer_id="PAYER-A", procedure_code="27447", diagnosis_code="M17.0",
        place_of_service="22", billed_amount=28450.00,
        service_date=date(2026, 11, 2), submitted_date=date(2026, 11, 9),
    )
    base.update(overrides)
    return Claim(**base)


def test_explanation_names_claim_and_codes():
    claim = make_claim()
    text = generate_explanation(claim)
    assert "CLM-0001" in text
    assert "27447" in text
    assert "M17.0" in text


def test_explanation_states_risk_band():
    claim = make_claim()
    text = generate_explanation(claim)
    # No prior auth + $28,450 billed -> logit -0.10 -> 48% -> MEDIUM.
    assert "MEDIUM" in text and "48%" in text


def test_explanation_passes_evaluation():
    claim = make_claim()
    result = evaluate_explanation(claim, generate_explanation(claim))
    assert result["passed"], result


def test_clean_claim_explanation_passes():
    claim = make_claim(procedure_code="99213", diagnosis_code="M54.5",
                       place_of_service="11", billed_amount=185.00,
                       service_date=date(2026, 11, 3),
                       submitted_date=date(2026, 11, 4))
    result = evaluate_explanation(claim, generate_explanation(claim))
    assert result["passed"], result


def test_evaluator_catches_invented_code():
    claim = make_claim()
    bad = generate_explanation(claim) + " Also check procedure 99999."
    result = evaluate_explanation(claim, bad)
    assert not result["passed"]
    assert "99999" in result["invented_codes"]


def test_evaluator_catches_invented_amount():
    claim = make_claim()
    bad = generate_explanation(claim) + " The billed amount was $99,999.00."
    result = evaluate_explanation(claim, bad)
    assert not result["passed"]
    assert 99999.0 in result["invented_amounts"]


def test_evaluator_catches_missing_driver():
    claim = make_claim()
    thin = (f"Claim {claim.claim_id} for procedure {claim.procedure_code} "
            f"with diagnosis {claim.diagnosis_code} has a denial risk of "
            "88% (HIGH).")
    result = evaluate_explanation(claim, thin)
    assert not result["passed"]
    assert result["missing_drivers"]


def test_consistency_same_claim_same_text():
    assert consistency_check(make_claim())


def test_prior_auth_mentioned_when_on_file():
    claim = make_claim(prior_auth=True)
    assert "Prior authorization is on file" in generate_explanation(claim)
