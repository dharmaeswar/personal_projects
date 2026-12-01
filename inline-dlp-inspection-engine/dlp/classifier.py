"""Statistical / ML-style document classification for DLP.

The classifier scores a document from explainable features — keyword
density per sensitivity category, digit density, character entropy, and
the detectors' own findings — and maps the score to a sensitivity label.
Every label names the features that produced it, so a classification is
reproducible from the report alone. This is a transparent scoring model,
not a claim of a trained production model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .detectors import Finding, _dedupe, find_all, shannon_entropy

LABELS = ("public", "internal", "confidential", "restricted")

# Keyword lists per sensitivity category. Weights reflect how strongly a
# term signals that the document carries that kind of sensitive data.
_KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "financial": [
        ("credit card", 0.30), ("card number", 0.30), ("bank account", 0.25),
        ("routing number", 0.25), ("trade secret", 0.35), ("merger", 0.15),
        ("earnings", 0.10), ("salary", 0.15), ("compensation", 0.15),
        ("invoice", 0.05), ("payment", 0.10),
    ],
    "health": [
        ("patient", 0.20), ("diagnosis", 0.30), ("medical record", 0.35),
        ("prescription", 0.25), ("blood type", 0.25), ("health insurance", 0.20),
        ("clinical", 0.15), ("treatment plan", 0.25),
    ],
    "credentials": [
        ("password", 0.30), ("api key", 0.30), ("secret key", 0.30),
        ("private key", 0.35), ("access token", 0.30), ("credentials", 0.20),
    ],
    "personal": [
        ("social security", 0.35), ("date of birth", 0.20), ("home address", 0.20),
        ("passport", 0.25), ("driver license", 0.25), ("employee id", 0.10),
    ],
}

# Finding kinds push the score up; secrets and payment data push hardest.
_KIND_WEIGHTS = {
    "secret": 0.45, "payment_card": 0.40, "bank_account": 0.38,
    "health_record": 0.35, "us_ssn": 0.42, "personal": 0.15,
}


@dataclass
class Classification:
    label: str
    score: float
    reasons: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.label not in LABELS:
            raise ValueError(f"unknown label {self.label!r}")
        if not 0.0 <= self.score <= 1.0:
            raise ValueError("score must be between 0 and 1")


def _keyword_score(text: str, reasons: list[str]) -> float:
    lowered = text.lower()
    total = 0.0
    for category, terms in _KEYWORDS.items():
        hits = 0
        for term, weight in terms:
            count = len(re.findall(re.escape(term), lowered))
            if count:
                hits += 1
                total += weight * min(count, 3)
        if hits:
            reasons.append(f"{category} keywords: {hits} distinct terms")
    return total


def _feature_score(text: str, reasons: list[str]) -> float:
    score = 0.0
    digits = sum(ch.isdigit() for ch in text)
    if text:
        digit_ratio = digits / len(text)
        if digit_ratio > 0.25:
            score += 0.15
            reasons.append(f"high digit density ({digit_ratio:.0%})")
    entropy = shannon_entropy(text)
    if entropy > 4.5:
        score += 0.10
        reasons.append(f"high character entropy ({entropy:.1f} bits)")
    return score


def classify(text: str) -> Classification:
    """Classify `text` and return its label, score, reasons, and findings."""
    return classify_with_findings(text, find_all(text))


def classify_with_findings(text: str,
                           findings: list[Finding]) -> Classification:
    """Classify `text` using already-computed detector findings.

    Used for chunked scans of large bodies: the detector work is done per
    chunk, while keyword and feature scoring still run over the full text.
    """
    reasons: list[str] = []
    findings = _dedupe(findings)
    score = 0.0
    score += _keyword_score(text, reasons)
    score += _feature_score(text, reasons)
    if findings:
        best = max(f.confidence for f in findings)
        kinds = {f.kind for f in findings}
        weight = max(_KIND_WEIGHTS.get(k, 0.10) for k in kinds)
        # Strongest finding sets the level; each extra finding adds a bit.
        score += weight + 0.10 * best + 0.05 * max(0, len(findings) - 1)
        reasons.append(
            f"{len(findings)} detector finding(s): "
            + ", ".join(sorted({f.detector for f in findings})))
    score = min(score, 1.0)
    if score >= 0.75:
        label = "restricted"
    elif score >= 0.50:
        label = "confidential"
    elif score >= 0.25:
        label = "internal"
    else:
        label = "public"
    if not reasons:
        reasons.append("no sensitive keywords, patterns, or findings")
    return Classification(label=label, score=round(score, 3),
                          reasons=reasons, findings=findings)
