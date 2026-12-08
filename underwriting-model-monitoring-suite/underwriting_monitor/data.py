"""Synthetic life-insurance underwriting book generator.

All data is synthetic and seeded. No real applicant, policyholder, or
insurer data is used, and nothing here is a claim about any real book
of business. The generator mirrors the fields an underwriting AI model
actually scores: applicant age band, sex, smoking status, BMI band,
face-amount band, and the model's risk score, plus the underwriting
decision and first-year post-issue experience (claim / lapse).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

AGE_BANDS = ["18-30", "31-45", "46-60", "61+"]
SEXES = ["F", "M"]
SMOKING = ["non-smoker", "smoker"]
BMI_BANDS = ["<25", "25-30", "30+"]
FACE_BANDS = ["<100k", "100k-500k", "500k+"]


@dataclass
class Application:
    """One underwritten application with its model score and outcome."""

    age_band: str
    sex: str
    smoking: str
    bmi_band: str
    face_band: str
    risk_score: float  # model output, 0 (lowest risk) to 1 (highest risk)
    decision: str  # approve-standard | approve-rated | decline
    overridden: bool = False  # underwriter overrode the model decision
    claim_first_year: bool = False
    lapsed_first_year: bool = False
    true_risk: float = 0.0  # pre-adjustment risk; 0.0 means "use risk_score"


def _risk_score(rng: random.Random, age_band: str, smoking: str,
                bmi_band: str) -> float:
    """Deterministic-ish risk score: older, smoker, higher-BMI applicants
    score higher, with seeded noise so the distribution is realistic."""
    base = {"18-30": 0.22, "31-45": 0.32, "46-60": 0.45, "61+": 0.58}[age_band]
    if smoking == "smoker":
        base += 0.18
    if bmi_band == "25-30":
        base += 0.05
    elif bmi_band == "30+":
        base += 0.11
    score = base + rng.gauss(0, 0.09)
    return max(0.01, min(0.99, score))


def _decision(rng: random.Random, score: float) -> str:
    if score < 0.45:
        return "approve-standard"
    if score < 0.65:
        return "approve-rated"
    return "decline"


def generate_book(n: int, seed: int = 42, *, drifted: bool = False,
                  biased: bool = False) -> list[Application]:
    """Generate ``n`` synthetic applications.

    ``drifted`` shifts the current-month mix toward older, higher-BMI
    applicants and lifts scores, the way a real book drifts when the
    applicant mix changes. ``biased`` makes the model score one sex
    higher for the same underlying risk, so fairness checks can catch it.
    """
    rng = random.Random(seed)
    book: list[Application] = []
    age_weights = [0.30, 0.35, 0.25, 0.10]
    if drifted:
        age_weights = [0.18, 0.30, 0.34, 0.18]
    for _ in range(n):
        age_band = rng.choices(AGE_BANDS, weights=age_weights)[0]
        sex = rng.choice(SEXES)
        smoking = rng.choices(SMOKING, weights=[0.82, 0.18])[0]
        bmi_band = rng.choices(BMI_BANDS, weights=[0.45, 0.35, 0.20])[0]
        if drifted and bmi_band == "<25":
            bmi_band = rng.choices(BMI_BANDS, weights=[0.30, 0.40, 0.30])[0]
        face_band = rng.choices(FACE_BANDS, weights=[0.40, 0.40, 0.20])[0]
        score = _risk_score(rng, age_band, smoking, bmi_band)
        true_risk = score
        if drifted:
            score = min(0.99, score + 0.06)
        if biased and sex == "F":
            score = min(0.99, score + 0.15)
        decision = _decision(rng, score)
        overridden = rng.random() < 0.04
        # Post-issue experience tracks the true risk, not the biased score,
        # so a biased score shows up as mis-calibration, not as real risk.
        claim = rng.random() < true_risk * 0.05
        lapsed = rng.random() < (0.10 if decision == "approve-rated" else 0.06)
        book.append(Application(age_band, sex, smoking, bmi_band, face_band,
                                round(score, 4), decision, overridden,
                                claim, lapsed, round(true_risk, 4)))
    return book


def approval_rate(book: list[Application]) -> float:
    """Share of applications approved (standard or rated)."""
    if not book:
        return 0.0
    approved = sum(1 for a in book if a.decision != "decline")
    return approved / len(book)


def decision_mix(book: list[Application]) -> dict[str, float]:
    """Share of each underwriting decision in the book."""
    mix = {"approve-standard": 0, "approve-rated": 0, "decline": 0}
    for a in book:
        mix[a.decision] += 1
    total = len(book) or 1
    return {k: round(v / total, 4) for k, v in mix.items()}
