"""Service orchestration: claim intake -> score -> events -> explain.

One function, `process_claim`, runs the whole workflow a new claim takes
through the service: validate, persist, score denial risk, publish the
Kafka-style events, and generate + evaluate the LLM-style explanation.
"""

from __future__ import annotations

from .claims import Claim
from .events import (
    TOPIC_CLAIM_ADJUDICATED,
    TOPIC_CLAIM_EXPLAINED,
    TOPIC_CLAIM_RECEIVED,
    TOPIC_CLAIM_SCORED,
    EventLog,
)
from .explainer import evaluate_explanation, generate_explanation
from .scorer import risk_band, score_claim
from .store import ClaimStore


def process_claim(claim: Claim, store: ClaimStore, events: EventLog) -> dict:
    """Run a claim through intake, scoring, events and explanation."""
    probability, features = score_claim(claim)
    claim.denial_risk = round(probability, 4)
    store.save(claim)
    events.publish(
        TOPIC_CLAIM_RECEIVED,
        key=claim.claim_id,
        value={"claim_id": claim.claim_id, "payer_id": claim.payer_id,
               "status": claim.status},
    )
    events.publish(
        TOPIC_CLAIM_SCORED,
        key=claim.claim_id,
        value={"claim_id": claim.claim_id,
               "denial_risk": claim.denial_risk,
               "risk_band": risk_band(probability),
               "drivers": sorted(features)},
    )
    explanation = generate_explanation(claim)
    evaluation = evaluate_explanation(claim, explanation)
    events.publish(
        TOPIC_CLAIM_EXPLAINED,
        key=claim.claim_id,
        value={"claim_id": claim.claim_id,
               "explanation": explanation,
               "evaluation_passed": evaluation["passed"]},
    )
    return {
        "claim": claim,
        "denial_risk": claim.denial_risk,
        "risk_band": risk_band(probability),
        "drivers": sorted(features),
        "explanation": explanation,
        "evaluation": evaluation,
    }


def adjudicate_claim(claim_id: str, approved: bool, reason: str,
                     store: ClaimStore, events: EventLog) -> Claim | None:
    """Record a payer decision and publish the adjudication event."""
    claim = store.get(claim_id)
    if claim is None:
        return None
    claim.status = "PAID" if approved else "DENIED"
    claim.denial_reason = None if approved else reason
    store.save(claim)
    events.publish(
        TOPIC_CLAIM_ADJUDICATED,
        key=claim.claim_id,
        value={"claim_id": claim.claim_id, "status": claim.status,
               "denial_reason": claim.denial_reason},
    )
    return claim
