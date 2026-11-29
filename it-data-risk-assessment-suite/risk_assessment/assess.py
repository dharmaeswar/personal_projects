"""Targeted risk assessments: inherent risk, control effectiveness,
and residual risk for IT and Data domains.

Ratings use the 1-5 scales a second-line risk team typically applies:
likelihood and impact combine into an inherent risk score, control
effectiveness discounts it, and the residual score maps to a rating
band (Low / Moderate / High / Critical) that drives reporting and
escalation.
"""

from dataclasses import dataclass

RATING_BANDS = ((1, 4, "Low"), (5, 9, "Moderate"),
                (10, 15, "High"), (16, 25, "Critical"))

# How much of the inherent risk a control-effectiveness rating removes.
EFFECTIVENESS_DISCOUNT = {
    "Ineffective": 0.0,
    "Partially Effective": 0.35,
    "Largely Effective": 0.65,
    "Effective": 0.85,
}


@dataclass
class Assessment:
    domain: str
    risk_name: str
    likelihood: int  # 1-5
    impact: int  # 1-5
    control_effectiveness: str
    control_ids: tuple = ()

    @property
    def inherent_score(self):
        return self.likelihood * self.impact

    @property
    def residual_score(self):
        discount = EFFECTIVENESS_DISCOUNT[self.control_effectiveness]
        return round(self.inherent_score * (1 - discount), 1)

    @property
    def rating(self):
        return rate_score(self.residual_score)


def rate_score(score):
    """Map a residual risk score (0-25, may be fractional) to a rating band.

    Residual scores can fall below 1 when strong controls discount a
    low inherent risk; anything under 5 is still Low.
    """
    if score <= 0 or score > 25:
        raise ValueError("score out of range: %r" % (score,))
    if score < 5:
        return "Low"
    if score < 10:
        return "Moderate"
    if score < 16:
        return "High"
    return "Critical"


def validate_assessment(assessment):
    """Return a list of validation problems; empty means valid."""
    problems = []
    if not 1 <= assessment.likelihood <= 5:
        problems.append("likelihood %r outside 1-5" % assessment.likelihood)
    if not 1 <= assessment.impact <= 5:
        problems.append("impact %r outside 1-5" % assessment.impact)
    if assessment.control_effectiveness not in EFFECTIVENESS_DISCOUNT:
        problems.append("unknown effectiveness %r"
                        % assessment.control_effectiveness)
    if not assessment.domain.strip():
        problems.append("domain is blank")
    if not assessment.risk_name.strip():
        problems.append("risk name is blank")
    return problems


def assess_domain(domain, risks):
    """Assess every risk in one domain; returns sorted by residual risk.

    Risks with validation problems are skipped and reported separately
    so a bad row never silently enters the assessment.
    """
    assessed, skipped = [], []
    for risk in risks:
        problems = validate_assessment(risk)
        if problems:
            skipped.append((risk, problems))
            continue
        assessed.append(risk)
    assessed.sort(key=lambda r: (-r.residual_score, -r.inherent_score))
    return assessed, skipped
