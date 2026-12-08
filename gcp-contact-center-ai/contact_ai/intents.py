"""CX Agent Studio-style intent routing.

A deterministic, rule-based intent classifier with the same shape a real
Dialogflow CX / Agent Studio agent exposes: an intent name, a confidence
score, and the parameters extracted from the utterance. The classifier is a
stand-in — a production agent swaps ``classify`` for the CX API call behind
the same return type — so routing, escalation, and regression tests all run
offline and reproducibly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Intent -> weighted trigger phrases. Weights let a strong phrase outrank a
# weak one when an utterance touches two intents (e.g. "claim" in a billing
# question is weaker than "bill" in the same sentence).
_INTENT_RULES: dict[str, list[tuple[str, float]]] = {
    "claims_status": [
        (r"\bclaim\b", 1.0),
        (r"\bstatus of (my|the) claim\b", 1.5),
        (r"\bclaim (number|id)\b", 1.2),
        (r"\bwas (my|the) claim (approved|denied|paid)\b", 1.5),
        (r"\breimbursement\b", 1.0),
    ],
    "billing": [
        (r"\bbill\b", 1.0),
        (r"\bbilling\b", 1.2),
        (r"\bpremium\b", 1.0),
        (r"\bpayment\b", 1.0),
        (r"\bpay (my|the) (bill|premium)\b", 1.5),
        (r"\bamount (due|owed)\b", 1.2),
        (r"\bdeductible\b", 1.0),
    ],
    "coverage": [
        (r"\bcover(ed|age|s)?\b", 1.0),
        (r"\bin[- ]network\b", 1.2),
        (r"\bbenefit(s)?\b", 1.0),
        (r"\bdoes (my|the) plan cover\b", 1.5),
        (r"\bcopay\b", 1.0),
        (r"\bprior authorization\b", 1.2),
    ],
    "appointment": [
        (r"\bappointment\b", 1.2),
        (r"\bschedule\b", 1.0),
        (r"\bbook (a|an|my)\b", 1.0),
        (r"\bdoctor('s)? visit\b", 1.0),
        (r"\breschedule\b", 1.2),
        (r"\bcancel (my|the) appointment\b", 1.5),
    ],
    "id_card": [
        (r"\bid card\b", 1.5),
        (r"\bmember(ship)? card\b", 1.2),
        (r"\bnew card\b", 1.0),
        (r"\breplacement card\b", 1.5),
        (r"\blost (my|the) card\b", 1.2),
    ],
    "pharmacy": [
        (r"\bprescription\b", 1.2),
        (r"\bpharmacy\b", 1.2),
        (r"\bmedication\b", 1.0),
        (r"\brefill\b", 1.2),
        (r"\bdrug\b", 0.8),
    ],
    "greeting": [
        (r"^(hi|hello|hey|good (morning|afternoon|evening))\b", 1.5),
        (r"\bthank(s| you)\b", 1.0),
    ],
}

# Confidence below this floor means the router must not guess: escalate.
FALLBACK_THRESHOLD = 0.55

# Claim numbers look like CLM-123456; member ids like M-1234567.
_CLAIM_RE = re.compile(r"\b(CLM-?\d{6,})\b", re.IGNORECASE)
_MEMBER_RE = re.compile(r"\b(M-?\d{6,})\b", re.IGNORECASE)
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


@dataclass(frozen=True)
class IntentResult:
    """One routing decision: intent, confidence 0..1, extracted params."""

    intent: str
    confidence: float
    parameters: dict = field(default_factory=dict)


def classify(text: str) -> IntentResult:
    """Route one utterance to an intent, or to ``fallback`` below threshold."""
    if not text or not text.strip():
        return IntentResult("fallback", 0.0)

    lowered = text.strip().lower()
    scores: dict[str, float] = {}
    for intent, rules in _INTENT_RULES.items():
        total = 0.0
        for pattern, weight in rules:
            if re.search(pattern, lowered):
                total += weight
        if total > 0:
            scores[intent] = total

    if not scores:
        return IntentResult("fallback", 0.0, _extract_parameters(text))

    best_intent = max(scores, key=lambda k: scores[k])
    best_score = scores[best_intent]
    # Confidence: share of the best intent's score over all matched scores,
    # scaled so a single clean match lands at 0.85 and a contested match
    # drops toward the fallback floor.
    total = sum(scores.values())
    confidence = round(min(0.95, 0.35 + 0.5 * (best_score / total)), 2)
    if best_score < 1.0 or confidence < FALLBACK_THRESHOLD:
        return IntentResult("fallback", confidence, _extract_parameters(text))
    return IntentResult(best_intent, confidence, _extract_parameters(text))


def _extract_parameters(text: str) -> dict:
    params: dict = {}
    claim = _CLAIM_RE.search(text)
    if claim:
        digits = re.sub(r"\D", "", claim.group(1))
        params["claim_number"] = f"CLM-{digits}"
    member = _MEMBER_RE.search(text)
    if member:
        params["member_id"] = member.group(1).upper()
    date = _DATE_RE.search(text)
    if date:
        params["date"] = date.group(1)
    return params
