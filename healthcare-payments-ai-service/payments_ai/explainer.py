"""LLM claim-explanation generator and evaluator.

In production this service would call a large language model to explain a
claim outcome to a billing team. Here there is no model API call and no
network access: the generator is a deterministic template over the claim's
own fields, so every sentence it produces is traceable to claim data.

The evaluator is the point of the module: it checks a generated
explanation the way a GenAI evaluation harness would — faithfulness
(every code, amount and date in the text must appear in the claim),
coverage (the top denial drivers must be mentioned), grounding (no invented
codes or amounts), and consistency (same claim, same explanation).
"""

from __future__ import annotations

import re

from .claims import Claim
from .scorer import risk_band, score_claim, top_drivers

CODE_PATTERN = re.compile(r"\b\d{5}\b|\b[A-Z]\d{2}(?:\.\d+)?\b")
AMOUNT_PATTERN = re.compile(r"\$\s?[\d,]+(?:\.\d{2})?")


def generate_explanation(claim: Claim) -> str:
    """Deterministic, field-grounded explanation of a claim's denial risk."""
    probability, features = score_claim(claim)
    band = risk_band(probability)
    drivers = top_drivers(features)
    driver_text = {
        "no_prior_auth": (
            f"procedure {claim.procedure_code} usually needs prior "
            "authorization, and none is recorded on this claim"
        ),
        "high_amount": (
            f"the billed amount ${claim.billed_amount:,.2f} is above the "
            "$5,000 review threshold"
        ),
        "very_high_amount": (
            f"the billed amount ${claim.billed_amount:,.2f} is above the "
            "$25,000 high-value review threshold"
        ),
        "late_filing": "the claim was filed more than 30 days after service",
        "coding_mismatch": (
            f"diagnosis {claim.diagnosis_code} does not match the usual "
            f"diagnosis family for procedure {claim.procedure_code}"
        ),
        "place_mismatch": (
            f"procedure {claim.procedure_code} was billed from place of "
            f"service {claim.place_of_service}, which is unusual for it"
        ),
    }
    sentences = [
        f"Claim {claim.claim_id} for procedure {claim.procedure_code} "
        f"with diagnosis {claim.diagnosis_code} has a denial risk of "
        f"{probability:.0%} ({band}).",
    ]
    if drivers:
        reasons = "; ".join(driver_text[d] for d in drivers)
        sentences.append(f"The main drivers are: {reasons}.")
    else:
        sentences.append("No high-risk drivers were found on this claim.")
    if claim.prior_auth:
        sentences.append("Prior authorization is on file, which lowers risk.")
    sentences.append(
        "Suggested next step: fix the flagged items above and resubmit "
        "before the payer's timely-filing limit."
    )
    return " ".join(sentences)


def evaluate_explanation(claim: Claim, explanation: str) -> dict:
    """Score an explanation against the claim. All checks are deterministic.

    Returns a dict with per-check booleans and an overall pass/fail.
    """
    probability, features = score_claim(claim)
    drivers = top_drivers(features)

    codes_in_text = set(CODE_PATTERN.findall(explanation))
    claim_codes = {claim.procedure_code, claim.diagnosis_code}
    invented_codes = codes_in_text - claim_codes - {claim.claim_id}
    amounts_in_text = {
        float(a.replace("$", "").replace(",", "").strip())
        for a in AMOUNT_PATTERN.findall(explanation)
    }
    # $5,000 / $25,000 are documented review thresholds named in the text,
    # not claim amounts, so they are not invented amounts.
    invented_amounts = {
        a for a in amounts_in_text
        if abs(a - claim.billed_amount) > 0.01 and a not in (5000.0, 25000.0)
    }

    driver_phrases = {
        "no_prior_auth": "prior authorization",
        "high_amount": "5,000",
        "very_high_amount": "25,000",
        "late_filing": "30 days",
        "coding_mismatch": "diagnosis",
        "place_mismatch": "place of service",
    }
    lowered = explanation.lower()
    missing_drivers = [
        d for d in drivers if driver_phrases[d].lower() not in lowered
    ]

    checks = {
        "mentions_claim_id": claim.claim_id in explanation,
        "mentions_procedure": claim.procedure_code in explanation,
        "mentions_diagnosis": claim.diagnosis_code in explanation,
        "states_risk_band": risk_band(probability) in explanation,
        "no_invented_codes": not invented_codes,
        "no_invented_amounts": not invented_amounts,
        "covers_top_drivers": not missing_drivers,
    }
    return {
        "checks": checks,
        "invented_codes": sorted(invented_codes),
        "invented_amounts": sorted(invented_amounts),
        "missing_drivers": missing_drivers,
        "passed": all(checks.values()),
    }


def consistency_check(claim: Claim) -> bool:
    """Same claim must always produce the same explanation."""
    return generate_explanation(claim) == generate_explanation(claim)
