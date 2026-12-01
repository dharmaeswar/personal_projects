"""Predictive denial-risk scorer.

A transparent logistic-regression-style scorer: each claim feature adds a
documented weight to a logit, which is squashed to a probability in [0, 1].
The weights are hand-set from published revenue-cycle denial drivers
(missing prior auth, high billed amounts, coding mismatch, late filing),
not fitted to real payer data — this is a demo model, and the README says
so. The scorer is deterministic: the same claim always scores the same.
"""

from __future__ import annotations

import math

from .claims import Claim

# Feature weights on the logit scale. Positive weight -> higher denial risk.
INTERCEPT = -2.20
WEIGHT_NO_PRIOR_AUTH = 1.10
WEIGHT_HIGH_AMOUNT = 0.55          # billed_amount > $5,000
WEIGHT_VERY_HIGH_AMOUNT = 0.45     # billed_amount > $25,000 (adds on top)
WEIGHT_LATE_FILING = 0.90          # submitted more than 30 days after service
WEIGHT_CODING_MISMATCH = 0.80      # procedure/diagnosis pair not in the map
WEIGHT_PLACE_MISMATCH = 0.35       # inpatient procedure billed from office

# Procedure codes that are expected to carry a prior authorization.
AUTH_EXPECTED = {"27447", "43239", "70553", "93306", "97110"}

# Plausible procedure -> diagnosis families (first letter of ICD-10 chapter).
CODING_MAP = {
    "99213": {"M", "J", "I", "E", "K"},   # office visit
    "27447": {"M"},                        # total knee arthroplasty
    "43239": {"K"},                        # upper GI endoscopy
    "70553": {"G", "S"},                   # MRI brain
    "93306": {"I"},                        # echocardiogram
    "97110": {"M", "S"},                   # therapeutic exercises
}

HIGH_RISK_THRESHOLD = 0.65
MEDIUM_RISK_THRESHOLD = 0.35


def _sigmoid(logit: float) -> float:
    return 1.0 / (1.0 + math.exp(-logit))


def score_features(claim: Claim) -> dict[str, float]:
    """Return the per-feature weight contributions for one claim."""
    features: dict[str, float] = {}
    if claim.procedure_code in AUTH_EXPECTED and not claim.prior_auth:
        features["no_prior_auth"] = WEIGHT_NO_PRIOR_AUTH
    if claim.billed_amount > 5_000:
        features["high_amount"] = WEIGHT_HIGH_AMOUNT
    if claim.billed_amount > 25_000:
        features["very_high_amount"] = WEIGHT_VERY_HIGH_AMOUNT
    days_to_file = (claim.submitted_date - claim.service_date).days
    if days_to_file > 30:
        features["late_filing"] = WEIGHT_LATE_FILING
    expected = CODING_MAP.get(claim.procedure_code)
    if expected is not None and claim.diagnosis_code[:1] not in expected:
        features["coding_mismatch"] = WEIGHT_CODING_MISMATCH
    if claim.procedure_code in {"27447", "43239"} and claim.place_of_service == "11":
        features["place_mismatch"] = WEIGHT_PLACE_MISMATCH
    return features


def score_claim(claim: Claim) -> tuple[float, dict[str, float]]:
    """Return (denial probability, feature contributions)."""
    features = score_features(claim)
    logit = INTERCEPT + sum(features.values())
    return _sigmoid(logit), features


def risk_band(probability: float) -> str:
    if probability >= HIGH_RISK_THRESHOLD:
        return "HIGH"
    if probability >= MEDIUM_RISK_THRESHOLD:
        return "MEDIUM"
    return "LOW"


def top_drivers(features: dict[str, float], limit: int = 3) -> list[str]:
    """Feature names ordered by weight, largest first."""
    return [
        name
        for name, _ in sorted(features.items(), key=lambda kv: -kv[1])[:limit]
    ]
