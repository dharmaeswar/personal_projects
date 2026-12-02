"""Model Risk & AI governance: the Hartford Model Governance layer.

The governance half of a Model Risk & AI team: AI risk assessments for
new AI use cases, third-party risk management for externally sourced
models and AI, findings tracking with remediation testing, and the
semi-annual model-inventory certification. Built on the inventory
register in ``governance.py`` — this module adds the AI and vendor
controls a model-governance analyst runs, not another pricing check.

All data is synthetic and seeded. Nothing here is a claim about any
real institution, vendor, or model.
"""

from dataclasses import dataclass, field

# AI risk dimensions, each scored 0 (lowest risk) to 3 (highest risk).
AI_DIMENSIONS = (
    "data_sensitivity",
    "decision_autonomy",
    "human_oversight",
    "vendor_dependency",
    "explainability",
    "business_impact",
)

# Weights: autonomy and business impact drive the tier hardest, because
# an automated, material decision is where a bad model hurts most.
AI_WEIGHTS = {
    "data_sensitivity": 2,
    "decision_autonomy": 3,
    "human_oversight": 2,
    "vendor_dependency": 2,
    "explainability": 1,
    "business_impact": 3,
}

# Weighted-score bands (max score 39). A use case is only as safe as
# its weakest control, so a single 3 in autonomy or impact lifts the
# tier by one band — see assess_ai_use_case.
AI_TIER_BANDS = ((9, "Low"), (18, "Medium"), (27, "High"))
AI_MAX_TIER = "Critical"

AI_CONTROLS = {
    "Low": [
        "Record the use case in the AI inventory",
        "Annual review of inputs and outputs",
    ],
    "Medium": [
        "Record the use case in the AI inventory",
        "Pre-use validation of the model and its data",
        "Ongoing monitoring with drift thresholds",
        "Named owner and annual re-assessment",
    ],
    "High": [
        "Record the use case in the AI inventory",
        "Pre-use independent validation before production use",
        "Ongoing monitoring with drift thresholds and escalation",
        "Human-in-the-loop review of material outputs",
        "Vendor evidence pack where a third party supplies the model",
        "Approval by the model risk committee",
    ],
    "Critical": [
        "Record the use case in the AI inventory",
        "Pre-use independent validation before production use",
        "Ongoing monitoring with drift thresholds and escalation",
        "Human-in-the-loop review of material outputs",
        "Vendor evidence pack where a third party supplies the model",
        "Approval by the model risk committee",
        "Quarterly re-assessment and board-level reporting",
    ],
}

VALID_FINDING_STATUS = (
    "open",
    "remediation_submitted",
    "retested",
    "closed",
)

# Vendor due-diligence items a governance analyst must evidence before
# an externally sourced model or AI tool is approved for use.
VENDOR_CHECKLIST = (
    "documentation_received",
    "validation_evidence",
    "data_handling_reviewed",
    "monitoring_in_place",
    "exit_plan",
)


def assess_ai_use_case(use_case_id, scores):
    """Score one AI use case and return its risk tier and controls.

    ``scores`` maps each dimension in AI_DIMENSIONS to 0–3. Returns a
    dict with the weighted score, the tier, and the controls the tier
    requires. A 3 in decision autonomy or business impact lifts the
    tier one band, because an automated material decision cannot sit
    in a low tier however clean the other dimensions look.
    """
    unknown = sorted(set(scores) - set(AI_DIMENSIONS))
    if unknown:
        raise ValueError(f"unknown AI risk dimensions: {unknown}")
    missing = sorted(set(AI_DIMENSIONS) - set(scores))
    if missing:
        raise ValueError(f"missing AI risk dimensions: {missing}")
    for dim, value in scores.items():
        if value not in (0, 1, 2, 3):
            raise ValueError(f"{dim} score must be 0-3, got {value}")
    weighted = sum(scores[d] * AI_WEIGHTS[d] for d in AI_DIMENSIONS)
    tier = AI_MAX_TIER
    for limit, name in AI_TIER_BANDS:
        if weighted <= limit:
            tier = name
            break
    bands = ["Low", "Medium", "High", "Critical"]
    if scores["decision_autonomy"] == 3 or scores["business_impact"] == 3:
        tier = bands[min(bands.index(tier) + 1, 3)]
    return {
        "use_case_id": use_case_id,
        "weighted_score": weighted,
        "risk_tier": tier,
        "required_controls": list(AI_CONTROLS[tier]),
    }


@dataclass
class VendorModelAssessment:
    """Third-party risk assessment for one externally sourced model."""

    vendor: str
    model_name: str
    evidence: dict = field(default_factory=dict)
    open_issues: list = field(default_factory=list)

    def missing_evidence(self):
        """Due-diligence items not yet evidenced for this vendor model."""
        return [item for item in VENDOR_CHECKLIST if not self.evidence.get(item, False)]

    def risk_rating(self):
        """Vendor risk rating from missing evidence and open issues."""
        missing = len(self.missing_evidence())
        if self.open_issues and missing >= 2:
            return "High"
        if missing >= 3:
            return "High"
        if missing >= 1 or self.open_issues:
            return "Elevated"
        return "Low"

    def remediation_issues(self):
        """Human-readable remediation issues for the vendor and owner."""
        issues = [
            f"Missing vendor evidence: {item.replace('_', ' ')}"
            for item in self.missing_evidence()
        ]
        issues.extend(f"Open vendor issue: {issue}" for issue in self.open_issues)
        return issues


@dataclass
class TrackedFinding:
    """One validation finding tracked through remediation and retest."""

    finding_id: str
    title: str
    severity: str  # High / Medium / Low
    owner: str
    due_day: int  # remediation due date, as a day count
    status: str = "open"

    def __post_init__(self):
        if self.severity not in ("High", "Medium", "Low"):
            raise ValueError("severity must be High, Medium or Low")
        if self.status not in VALID_FINDING_STATUS:
            raise ValueError(f"unknown finding status: {self.status}")

    def submit_remediation(self):
        if self.status != "open":
            raise ValueError(f"cannot submit remediation from status {self.status}")
        self.status = "remediation_submitted"

    def retest(self, passed):
        """Record the remediation retest: pass closes, fail reopens."""
        if self.status != "remediation_submitted":
            raise ValueError(f"cannot retest from status {self.status}")
        self.status = "closed" if passed else "open"

    def reopen(self):
        if self.status != "closed":
            raise ValueError(f"cannot reopen from status {self.status}")
        self.status = "open"

    def remediation_overdue(self, as_of_day):
        """True when remediation is still outstanding past its due day."""
        return self.status != "closed" and as_of_day > self.due_day


def findings_summary(findings, as_of_day):
    """Counts and overdue list for a findings register."""
    by_status = {status: 0 for status in VALID_FINDING_STATUS}
    for finding in findings:
        by_status[finding.status] += 1
    overdue = [
        f"{f.finding_id} ({f.title}): {f.severity}, owner {f.owner}, "
        f"due day {f.due_day}"
        for f in findings
        if f.remediation_overdue(as_of_day)
    ]
    return {
        "total": len(findings),
        "by_status": by_status,
        "open_high": sum(
            1 for f in findings if f.status != "closed" and f.severity == "High"
        ),
        "overdue": overdue,
    }


def certify_inventory(records, validation_due):
    """Semi-annual model-inventory certification check.

    ``records`` are governance.ModelRecord entries; ``validation_due``
    is governance.validation_due. A record certifies when it has an
    accountable owner, its validation is inside cadence, and it is not
    in use with an open High finding. Returns the certification result
    with every incomplete entry and its reason, so the committee sees
    exactly what blocks sign-off.
    """
    incomplete = []
    for rec in records:
        reasons = []
        if not rec.owner.strip():
            reasons.append("no accountable owner")
        if validation_due(rec):
            reasons.append(
                f"validation overdue ({rec.months_since_validation} months)"
            )
        if rec.stage == "in_use" and any(
            f.severity == "High" for f in rec.findings
        ):
            reasons.append("in use with an open High finding")
        if reasons:
            incomplete.append({"model_id": rec.model_id, "reasons": reasons})
    return {
        "certified": not incomplete,
        "total": len(records),
        "complete": len(records) - len(incomplete),
        "incomplete": incomplete,
    }
