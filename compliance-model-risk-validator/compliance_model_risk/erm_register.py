"""Enterprise risk register and metrics repository (synthetic data).

Supports ERM-style work: identifying, assessing, monitoring and reporting
complex risks across business units. Each risk carries inherent likelihood
and impact, mitigating controls, a residual score, an owner, a remediation
due date and a metrics history. The module quantifies residual risk,
flags material trends, checks reporting consistency (missing owner,
evidence or narrative), and builds committee-ready summary counts.
No ESG, GHG or disclosure-framework claim is made here.
"""
from dataclasses import dataclass, field
from datetime import date


@dataclass
class Risk:
    risk_id: str
    business_unit: str
    category: str
    likelihood: int          # 1..5 inherent
    impact: int              # 1..5 inherent
    control_effectiveness: float  # 0..1
    owner: str = ""
    narrative: str = ""
    evidence: str = ""
    remediation_due: date | None = None
    metrics: list = field(default_factory=list)  # [(period, value)]

    @property
    def inherent_score(self):
        return self.likelihood * self.impact

    @property
    def residual_score(self):
        return round(self.inherent_score * (1 - self.control_effectiveness), 2)

    @property
    def material(self):
        return self.residual_score >= 10


def trend(risk):
    """Relative change first->last metric; None with <2 points or zero base."""
    if len(risk.metrics) < 2 or risk.metrics[0][1] == 0:
        return None
    first, last = risk.metrics[0][1], risk.metrics[-1][1]
    return round((last - first) / abs(first), 4)


def consistency_issues(risk):
    issues = []
    if not risk.owner:
        issues.append("missing owner")
    if not risk.narrative:
        issues.append("missing narrative")
    if not risk.evidence:
        issues.append("missing supporting evidence")
    if not (1 <= risk.likelihood <= 5 and 1 <= risk.impact <= 5):
        issues.append("likelihood/impact out of 1..5 range")
    if not (0 <= risk.control_effectiveness <= 1):
        issues.append("control effectiveness out of 0..1 range")
    return issues


def overdue(risks, today):
    return [r.risk_id for r in risks
            if r.remediation_due and r.remediation_due < today and r.material]


def committee_summary(risks, today):
    return {
        "total_risks": len(risks),
        "material_risks": [r.risk_id for r in risks if r.material],
        "rising_trends": [r.risk_id for r in risks
                          if (trend(r) or 0) > 0.10],
        "overdue_material": overdue(risks, today),
        "reporting_gaps": {r.risk_id: consistency_issues(r) for r in risks
                           if consistency_issues(r)},
        "by_business_unit": {bu: sum(1 for r in risks if r.business_unit == bu)
                             for bu in sorted({r.business_unit for r in risks})},
    }
