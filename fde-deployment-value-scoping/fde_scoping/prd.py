"""Author and validate a Product Requirements Document (PRD) for a pilot.

The Deployment Strategist owns the "why" and "what": the PRD scopes the
Minimum Viable Product, states measurable success criteria, and sets the
timeline the FDE engineers build against. A PRD is only shippable when
every section is filled and every success criterion is measurable.
"""

from dataclasses import dataclass, field


@dataclass
class SuccessCriterion:
    """One measurable pilot outcome, e.g. 'cut report time by 40%'."""
    description: str
    metric: str
    target: float
    unit: str
    baseline: float | None = None

    def is_measurable(self) -> bool:
        return bool(self.metric.strip()) and self.target != self.baseline

    def met_by(self, observed: float) -> bool:
        """True when the observed value reaches the target (higher is better)."""
        return observed >= self.target


@dataclass
class PRD:
    """A pilot PRD: problem, MVP scope, success criteria, timeline."""
    title: str
    customer: str
    problem_statement: str
    mvp_scope: list = field(default_factory=list)
    out_of_scope: list = field(default_factory=list)
    success_criteria: list = field(default_factory=list)
    timeline_weeks: int = 0

    def add_scope_item(self, item: str) -> None:
        self.mvp_scope.append(item)

    def add_success_criterion(self, criterion: SuccessCriterion) -> None:
        self.success_criteria.append(criterion)

    def validation_errors(self) -> list:
        errors = []
        if not self.problem_statement.strip():
            errors.append("problem statement is empty")
        if not self.mvp_scope:
            errors.append("MVP scope has no items")
        if not self.success_criteria:
            errors.append("no success criteria defined")
        for c in self.success_criteria:
            if not c.is_measurable():
                errors.append(f"success criterion not measurable: {c.description}")
        if self.timeline_weeks <= 0:
            errors.append("timeline must be a positive number of weeks")
        overlap = set(self.mvp_scope) & set(self.out_of_scope)
        if overlap:
            errors.append(f"items both in and out of scope: {sorted(overlap)}")
        return errors

    def is_shippable(self) -> bool:
        return not self.validation_errors()

    def criteria_met(self, observed: dict) -> dict:
        """observed maps metric name -> observed value; returns pass/fail."""
        return {
            c.metric: c.met_by(observed.get(c.metric, float("-inf")))
            for c in self.success_criteria
        }
