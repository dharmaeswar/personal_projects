"""AI governance: use-case intake, risk assessment and approval gate.

Portfolio model of the workflow a Senior AI Governance Analyst runs:
register an AI use case, score it across responsible-AI dimensions
(fairness, transparency, explainability, accountability, privacy,
safety), map the required controls to NIST AI Risk Management Framework
functions (GOVERN, MAP, MEASURE, MANAGE) and ISO/IEC 42001
management-system clauses, and gate approval on those controls being
in place.

The framework names are labels taken from the published frameworks so
the control set is traceable. This is a local model of the workflow,
not a certification, not production governance tooling, and not a claim
of hands-on experience operating either framework in a job. All use
cases and data are synthetic and seeded in code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

DIMENSIONS = (
    "fairness",
    "transparency",
    "explainability",
    "accountability",
    "privacy",
    "safety",
)

# Risk tiers, from the highest dimension score (0-3) of a use case.
TIER_BY_MAX_SCORE = {0: "Low", 1: "Moderate", 2: "High", 3: "Critical"}

# Control catalog. Each control names the NIST AI RMF function it sits
# under and the ISO/IEC 42001 clause it traces to, plus the responsible-AI
# dimension it protects and the minimum dimension score that makes it
# required for a use case.
CONTROLS = [
    {
        "id": "GOV-01",
        "nist_function": "GOVERN",
        "iso_clause": "6.2 AI policy",
        "dimension": "accountability",
        "min_score": 1,
        "description": "Named accountable owner and documented intended purpose for the use case.",
    },
    {
        "id": "GOV-02",
        "nist_function": "GOVERN",
        "iso_clause": "6.2.2 AI policy review",
        "dimension": "accountability",
        "min_score": 2,
        "description": "Human review step before any automated decision reaches a customer.",
    },
    {
        "id": "MAP-01",
        "nist_function": "MAP",
        "iso_clause": "8.2 AI risk assessment",
        "dimension": "fairness",
        "min_score": 1,
        "description": "Documented impact assessment naming the affected population and the harm if the model is wrong.",
    },
    {
        "id": "MAP-02",
        "nist_function": "MAP",
        "iso_clause": "8.2 AI risk assessment",
        "dimension": "privacy",
        "min_score": 1,
        "description": "Data inventory for the use case: source datasets from the catalog, classification, and personal-data flag.",
    },
    {
        "id": "MAP-03",
        "nist_function": "MAP",
        "iso_clause": "8.3 AI system impact assessment",
        "dimension": "safety",
        "min_score": 2,
        "description": "Misuse and failure-mode review for externally facing or safety-relevant outputs.",
    },
    {
        "id": "MEA-01",
        "nist_function": "MEASURE",
        "iso_clause": "9.1 Monitoring and measurement",
        "dimension": "fairness",
        "min_score": 2,
        "description": "Disaggregated performance measurement across the affected population, with a recorded threshold.",
    },
    {
        "id": "MEA-02",
        "nist_function": "MEASURE",
        "iso_clause": "9.1 Monitoring and measurement",
        "dimension": "explainability",
        "min_score": 1,
        "description": "Explanation record for each decision: inputs relied on and a human-readable reason.",
    },
    {
        "id": "MEA-03",
        "nist_function": "MEASURE",
        "iso_clause": "9.1 Monitoring and measurement",
        "dimension": "transparency",
        "min_score": 2,
        "description": "Disclosure to affected people that AI is involved and what it decides.",
    },
    {
        "id": "MAN-01",
        "nist_function": "MANAGE",
        "iso_clause": "8.4 AI risk treatment",
        "dimension": "safety",
        "min_score": 1,
        "description": "Mitigation plan with an owner and a date for every risk scored 2 or higher.",
    },
    {
        "id": "MAN-02",
        "nist_function": "MANAGE",
        "iso_clause": "10.2 Continual improvement",
        "dimension": "privacy",
        "min_score": 2,
        "description": "Masking or minimisation applied to personal data before model input, verified against the catalog.",
    },
]


@dataclass
class AIUseCase:
    """One AI use case put forward for governance review."""

    use_case_id: str
    name: str
    owner: str
    domain: str
    model_type: str  # "generative", "predictive", or "rules"
    datasets: List[str] = field(default_factory=list)
    personal_data: bool = False
    automated_decision: bool = False
    external_facing: bool = False
    human_review: bool = True
    implemented_controls: List[str] = field(default_factory=list)

    def validate(self) -> None:
        if not self.use_case_id:
            raise ValueError("use_case_id is required")
        if not self.name:
            raise ValueError("name is required")
        if self.model_type not in ("generative", "predictive", "rules"):
            raise ValueError(f"unknown model_type {self.model_type!r}")
        unknown = sorted(set(self.implemented_controls) - {c["id"] for c in CONTROLS})
        if unknown:
            raise ValueError(f"unknown control ids: {unknown}")


def score_dimensions(use_case: AIUseCase) -> Dict[str, int]:
    """Score each responsible-AI dimension 0-3 from the use case facts.

    Scoring is rule-based and deterministic: a risk factor present in
    the use case raises the dimensions it touches. A use case with no
    risk factors scores 0 everywhere (Low tier).
    """
    use_case.validate()
    scores = {d: 0 for d in DIMENSIONS}
    if use_case.personal_data:
        scores["privacy"] = max(scores["privacy"], 2)
    if use_case.automated_decision:
        scores["fairness"] = max(scores["fairness"], 2)
        scores["accountability"] = max(scores["accountability"], 2)
        scores["transparency"] = max(scores["transparency"], 1)
    if use_case.external_facing:
        scores["transparency"] = max(scores["transparency"], 2)
        scores["safety"] = max(scores["safety"], 1)
    if use_case.model_type == "generative":
        scores["explainability"] = max(scores["explainability"], 2)
        scores["safety"] = max(scores["safety"], 2)
        scores["transparency"] = max(scores["transparency"], 1)
    if use_case.model_type == "predictive" and use_case.automated_decision:
        scores["explainability"] = max(scores["explainability"], 1)
    if not use_case.human_review and use_case.automated_decision:
        scores["accountability"] = 3
        scores["fairness"] = max(scores["fairness"], 3)
    if use_case.external_facing and use_case.model_type == "generative":
        scores["safety"] = 3
    return scores


def risk_tier(scores: Dict[str, int]) -> str:
    """Overall tier from the highest dimension score."""
    return TIER_BY_MAX_SCORE[max(scores.values())]


def required_controls(scores: Dict[str, int]) -> List[dict]:
    """Controls a use case must have, given its dimension scores."""
    return [c for c in CONTROLS if scores[c["dimension"]] >= c["min_score"]]


@dataclass
class Assessment:
    use_case_id: str
    name: str
    scores: Dict[str, int]
    tier: str
    required: List[dict]
    missing: List[dict]
    verdict: str  # APPROVED, CONDITIONAL, or BLOCKED
    findings: List[str]

    def to_dict(self) -> dict:
        return {
            "use_case_id": self.use_case_id,
            "name": self.name,
            "scores": self.scores,
            "tier": self.tier,
            "required_controls": [c["id"] for c in self.required],
            "missing_controls": [c["id"] for c in self.missing],
            "verdict": self.verdict,
            "findings": self.findings,
        }


def assess(use_case: AIUseCase) -> Assessment:
    """Run the full assessment for one use case and gate approval."""
    scores = score_dimensions(use_case)
    tier = risk_tier(scores)
    required = required_controls(scores)
    implemented = set(use_case.implemented_controls)
    missing = [c for c in required if c["id"] not in implemented]
    findings: List[str] = []
    for dim in DIMENSIONS:
        if scores[dim] >= 2:
            findings.append(
                f"{dim} scored {scores[dim]}/3 for {use_case.use_case_id}: "
                f"controls {', '.join(c['id'] for c in required if c['dimension'] == dim)} apply."
            )
    for c in missing:
        findings.append(
            f"Missing control {c['id']} ({c['nist_function']} / ISO/IEC 42001 {c['iso_clause']}): {c['description']}"
        )
    if not missing:
        verdict = "APPROVED"
    elif tier in ("High", "Critical"):
        verdict = "BLOCKED"
    else:
        verdict = "CONDITIONAL"
    findings.append(
        f"Verdict {verdict}: tier {tier}, {len(required)} required controls, {len(missing)} missing."
    )
    return Assessment(
        use_case_id=use_case.use_case_id,
        name=use_case.name,
        scores=scores,
        tier=tier,
        required=required,
        missing=missing,
        verdict=verdict,
        findings=findings,
    )


def assess_all(use_cases: List[AIUseCase]) -> List[Assessment]:
    """Assess every use case; duplicate ids are rejected."""
    seen = set()
    for uc in use_cases:
        if uc.use_case_id in seen:
            raise ValueError(f"duplicate use_case_id {uc.use_case_id!r}")
        seen.add(uc.use_case_id)
    return [assess(uc) for uc in use_cases]
