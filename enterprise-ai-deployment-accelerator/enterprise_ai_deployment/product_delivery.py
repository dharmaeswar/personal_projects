"""Applied AI product delivery: prototype feature to production release.

Added Dec 14, 2026 for the Unum Software Engineer II, AI Products role
(req 836695): an Applied AI team that designs and builds software with
business and technology partners, experiments with AI-driven solutions,
and moves successful concepts from prototype to production with unit
testing, continuous integration, code reviews, estimation, a shared
definition of done, and automated regression testing.

This module models that delivery discipline, not any real insurer
system. All data is synthetic. No Unum or Colonial Life affiliation,
no real member, employer, claim or benefit data, and no model calls:
an AI feature here is a backlog item whose prototype evidence and
definition-of-done checklist decide whether it may be promoted.
"""

from dataclasses import dataclass, field

# Definition of done, shared by engineering, test, UX and business
# partners. Every item must be true before production promotion.
DEFINITION_OF_DONE = (
    "business_requirements_confirmed",
    "ux_design_reviewed",
    "unit_tests_passing",
    "automated_regression_passing",
    "code_review_approved",
    "ci_pipeline_green",
    "documentation_updated",
    "performance_criteria_met",
    "support_handover_ready",
)

STAGES = ("idea", "prototype", "pilot", "production", "retired")


@dataclass
class AIFeature:
    """One AI product feature moving through Agile delivery."""

    name: str
    stakeholder: str
    estimate_points: int
    stage: str = "idea"
    done: dict = field(default_factory=dict)
    prototype_pass_rate: float = 0.0
    impediments: list = field(default_factory=list)

    def __post_init__(self):
        if not self.name.strip():
            raise ValueError("feature name is required")
        if self.estimate_points not in (1, 2, 3, 5, 8, 13):
            raise ValueError("estimate must be a Fibonacci story point value")
        if self.stage not in STAGES:
            raise ValueError(f"stage must be one of {STAGES}")
        if not 0.0 <= self.prototype_pass_rate <= 1.0:
            raise ValueError("prototype_pass_rate must be between 0 and 1")
        unknown = set(self.done) - set(DEFINITION_OF_DONE)
        if unknown:
            raise ValueError(f"unknown definition-of-done items: {unknown}")


def missing_done_items(feature: AIFeature) -> list:
    """Definition-of-done items not yet satisfied, in checklist order."""
    return [item for item in DEFINITION_OF_DONE
            if not feature.done.get(item, False)]


def promotion_decision(feature: AIFeature,
                       min_prototype_pass_rate: float = 0.8) -> dict:
    """Decide whether a prototype may move to production.

    Promotion needs three things at once: the feature has reached at
    least pilot stage, its prototype evidence clears the pass-rate
    bar, and every definition-of-done item is satisfied with no open
    impediment. The report names every blocker so the Agile team can
    act on it in the next sprint instead of guessing.
    """
    blockers = []
    if feature.stage not in ("prototype", "pilot"):
        blockers.append(
            f"stage is {feature.stage}; only prototype/pilot can promote")
    if feature.prototype_pass_rate < min_prototype_pass_rate:
        blockers.append(
            f"prototype pass rate {feature.prototype_pass_rate:.2f} "
            f"below {min_prototype_pass_rate:.2f}")
    blockers.extend(f"definition of done: {item}"
                    for item in missing_done_items(feature))
    blockers.extend(f"impediment: {item}" for item in feature.impediments)
    return {"feature": feature.name, "promote": not blockers,
            "blockers": blockers}


def promote(feature: AIFeature,
            min_prototype_pass_rate: float = 0.8) -> dict:
    """Promote to production only when the decision allows it."""
    decision = promotion_decision(feature, min_prototype_pass_rate)
    if decision["promote"]:
        feature.stage = "production"
    return decision


def sprint_report(features) -> dict:
    """ALM-style sprint summary: points, stages, blockers, readiness."""
    by_stage = {stage: 0 for stage in STAGES}
    for feature in features:
        by_stage[feature.stage] += 1
    ready = [f.name for f in features if promotion_decision(f)["promote"]]
    blocked = {f.name: promotion_decision(f)["blockers"]
               for f in features
               if f.stage in ("prototype", "pilot")
               and promotion_decision(f)["blockers"]}
    return {
        "features": len(features),
        "total_estimate_points": sum(f.estimate_points for f in features),
        "by_stage": by_stage,
        "ready_for_production": ready,
        "blocked": blocked,
        "open_impediments": sum(len(f.impediments) for f in features),
    }


def seeded_benefits_backlog() -> list:
    """Synthetic employee-benefits AI backlog for demos and tests.

    Illustrative only: generic benefits concepts (disability, life,
    enrollment) with invented names and numbers. Not a real product
    backlog and not affiliated with any insurer.
    """
    complete = {item: True for item in DEFINITION_OF_DONE}
    almost = dict(complete, automated_regression_passing=False,
                  support_handover_ready=False)
    return [
        AIFeature("Benefits question assistant", "HR operations", 8,
                  stage="pilot", done=dict(complete),
                  prototype_pass_rate=0.92),
        AIFeature("Enrollment guidance prototype", "Benefits team", 5,
                  stage="prototype", done=almost,
                  prototype_pass_rate=0.86,
                  impediments=["UX review slot pending"]),
        AIFeature("Claim status explainer", "Claims operations", 13,
                  stage="prototype", done={},
                  prototype_pass_rate=0.61),
        AIFeature("Document summarizer idea", "Underwriting", 3),
    ]
