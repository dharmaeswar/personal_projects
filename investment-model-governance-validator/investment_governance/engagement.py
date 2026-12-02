"""MRM engagement execution: validation plans, limitations, reporting.

The governance module keeps the model inventory and its cadence; this
module runs one independent validation engagement end to end, the way a
Model Risk Management practitioner or consultant would: build a
validation plan from the model's type and risk tier, work the plan's
effective-challenge activities across the SR 11-7 areas (conceptual
soundness, data quality and controls, outcomes analysis, implementation
verification, use and approvals), record the model limitations the
validation identifies, monitor their remediation actions to closure,
and render the validation report with an overall conclusion.
"""

from dataclasses import dataclass, field
from datetime import date

MODEL_TYPES = ("credit", "market", "forecasting", "ai_ml", "other")
RISK_TIERS = ("high", "medium", "low")
ACTIVITY_STATUSES = ("not_started", "in_progress", "complete", "not_applicable")
LIMITATION_STATUSES = ("open", "in_progress", "remediated", "accepted_risk")
SEVERITIES = ("High", "Medium", "Low")

# The validation activities every engagement works, grouped by the
# SR 11-7 area they evidence. Tier rules below decide which are
# required for a given model.
ACTIVITY_CATALOG = (
    ("conceptual_soundness", "Review model design and intended use"),
    ("conceptual_soundness", "Assess underlying theoretical approach"),
    ("conceptual_soundness", "Review model specification and estimation"),
    ("data_quality", "Test model input data quality and controls"),
    ("data_quality", "Verify data lineage and transformations"),
    ("outcomes_analysis", "Perform outcomes analysis and backtesting"),
    ("outcomes_analysis", "Benchmark against an alternative approach"),
    ("outcomes_analysis", "Replicate key model outputs independently"),
    ("implementation", "Verify implementation matches documentation"),
    ("implementation", "Run development and implementation testing"),
    ("use_and_approvals", "Review model documentation and governance"),
    ("use_and_approvals", "Confirm approvals and use restrictions"),
)

# Activities a low-tier model may scope out; everything else is
# required for every tier. High-tier models may scope out nothing.
_LOW_TIER_OPTIONAL = {
    "Benchmark against an alternative approach",
    "Replicate key model outputs independently",
}
_MEDIUM_TIER_OPTIONAL = {"Replicate key model outputs independently"}


@dataclass
class ValidationActivity:
    """One planned validation activity and its execution state."""

    area: str
    name: str
    required: bool = True
    status: str = "not_started"
    evidence: str = ""
    justification: str = ""  # required when status is not_applicable

    def __post_init__(self):
        if self.status not in ACTIVITY_STATUSES:
            raise ValueError(f"status must be one of {ACTIVITY_STATUSES}")
        if self.status == "not_applicable" and not self.justification:
            raise ValueError("a not_applicable activity needs a justification")
        if self.status == "not_applicable" and self.required:
            raise ValueError("a required activity cannot be scoped out")


@dataclass
class ValidationPlan:
    """A validation plan for one model, built from type and tier."""

    model_name: str
    model_type: str
    risk_tier: str
    activities: list = field(default_factory=list)

    def __post_init__(self):
        if self.model_type not in MODEL_TYPES:
            raise ValueError(f"model_type must be one of {MODEL_TYPES}")
        if self.risk_tier not in RISK_TIERS:
            raise ValueError(f"risk_tier must be one of {RISK_TIERS}")
        if not self.activities:
            self.activities = build_activities(self.risk_tier)

    def coverage(self) -> float:
        """Share of required activities that are complete, 0.0 to 1.0."""
        required = [a for a in self.activities if a.required]
        if not required:
            return 1.0
        done = sum(1 for a in required if a.status == "complete")
        return done / len(required)

    def is_complete(self) -> bool:
        return self.coverage() == 1.0

    def open_activities(self) -> list:
        return [
            a
            for a in self.activities
            if a.required and a.status != "complete"
        ]


def build_activities(risk_tier: str) -> list:
    """The activity set for a tier: high requires all, low fewest."""
    if risk_tier not in RISK_TIERS:
        raise ValueError(f"risk_tier must be one of {RISK_TIERS}")
    optional = {
        "high": set(),
        "medium": _MEDIUM_TIER_OPTIONAL,
        "low": _LOW_TIER_OPTIONAL,
    }[risk_tier]
    return [
        ValidationActivity(area=area, name=name, required=name not in optional)
        for area, name in ACTIVITY_CATALOG
    ]


@dataclass
class Limitation:
    """A model limitation found in validation, with its remediation."""

    title: str
    severity: str  # High / Medium / Low
    detail: str
    remediation_action: str
    owner: str
    due_date: date
    status: str = "open"

    def __post_init__(self):
        if self.severity not in SEVERITIES:
            raise ValueError("severity must be High, Medium or Low")
        if self.status not in LIMITATION_STATUSES:
            raise ValueError(f"status must be one of {LIMITATION_STATUSES}")

    def is_open(self) -> bool:
        return self.status in ("open", "in_progress")

    def is_overdue(self, as_of: date) -> bool:
        return self.is_open() and self.due_date < as_of


def overdue_limitations(limitations: list, as_of: date) -> list:
    """Open limitations past their remediation due date."""
    return [lim for lim in limitations if lim.is_overdue(as_of)]


def overall_conclusion(plan: ValidationPlan, limitations: list) -> str:
    """The engagement's overall conclusion from coverage and findings.

    An incomplete plan cannot support a conclusion. Open High-severity
    limitations cap the conclusion at Satisfactory With Limitations;
    any other open limitation does the same at lower urgency, and a
    fully remediated limitation set supports Satisfactory.
    """
    if not plan.is_complete():
        return "In Progress"
    if any(lim.is_open() for lim in limitations):
        return "Satisfactory With Limitations"
    return "Satisfactory"


def render_validation_report(
    plan: ValidationPlan, limitations: list, as_of: date
) -> str:
    """Render the validation report as plain text.

    Sections: scope, activity coverage by SR 11-7 area, limitations
    with remediation monitoring, and the overall conclusion — the
    structure a client's model approval function, audit, and regulators
    expect a validation report to follow.
    """
    lines = [
        f"Model Validation Report — {plan.model_name}",
        f"Model type: {plan.model_type} | Risk tier: {plan.risk_tier}",
        "",
        "Scope and coverage",
    ]
    for area in dict.fromkeys(a.area for a in plan.activities):
        scoped = [a for a in plan.activities if a.area == area]
        done = sum(1 for a in scoped if a.required and a.status == "complete")
        req = sum(1 for a in scoped if a.required)
        lines.append(f"- {area}: {done}/{req} required activities complete")
    lines.append(f"- Overall coverage: {plan.coverage():.0%}")
    lines.append("")
    lines.append("Limitations and remediation monitoring")
    if not limitations:
        lines.append("- None identified.")
    for lim in limitations:
        flag = " OVERDUE" if lim.is_overdue(as_of) else ""
        lines.append(
            f"- [{lim.severity}] {lim.title} — status {lim.status}, "
            f"owner {lim.owner}, due {lim.due_date.isoformat()}{flag}"
        )
        lines.append(f"  Remediation: {lim.remediation_action}")
    lines.append("")
    lines.append(f"Overall conclusion: {overall_conclusion(plan, limitations)}")
    return "\n".join(lines) + "\n"
