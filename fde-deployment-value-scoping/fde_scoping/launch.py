"""Day-0 launch readiness, QA sign-off, and adoption tracking.

The strategist owns the launch: hands-on QA of the delivered solution,
the war-room runbook, and proving the defined business value after go-live
by tracking adoption against the PRD's success criteria.
"""

from dataclasses import dataclass, field


@dataclass
class QACheck:
    description: str
    passed: bool = False
    notes: str = ""


@dataclass
class Launch:
    """Launch readiness for one pilot: QA gates, runbook, adoption."""
    pilot_name: str
    qa_checks: list = field(default_factory=list)
    runbook_steps: list = field(default_factory=list)
    adoption: dict = field(default_factory=dict)  # metric -> (target, actual, higher_is_better)

    def add_qa_check(self, check: QACheck) -> None:
        self.qa_checks.append(check)

    def add_runbook_step(self, step: str) -> None:
        self.runbook_steps.append(step)

    def record_adoption(self, metric: str, target: float, actual: float,
                          higher_is_better: bool = True) -> None:
        """Record an adoption outcome. Some metrics (e.g. scrap rate) prove
        value when they go DOWN, so the direction is explicit per metric."""
        self.adoption[metric] = (target, actual, higher_is_better)

    @property
    def qa_pass_rate(self) -> float:
        if not self.qa_checks:
            return 0.0
        passed = sum(1 for c in self.qa_checks if c.passed)
        return round(100.0 * passed / len(self.qa_checks), 1)

    @property
    def failed_qa(self) -> list:
        return [c for c in self.qa_checks if not c.passed]

    def is_ready_to_launch(self) -> bool:
        """Launch needs every QA check passed and a non-empty runbook."""
        return self.qa_pass_rate == 100.0 and bool(self.runbook_steps)

    def adoption_report(self) -> dict:
        """Per metric: target, actual, and whether the value was proven."""
        return {
            metric: {
                "target": target,
                "actual": actual,
                "value_proven": (actual >= target if higher_is_better
                                 else actual <= target),
            }
            for metric, (target, actual, higher_is_better)
            in self.adoption.items()
        }

    def value_proven(self) -> bool:
        """True only when every tracked adoption metric hit its target."""
        return bool(self.adoption) and all(
            (actual >= target if higher_is_better else actual <= target)
            for target, actual, higher_is_better in self.adoption.values()
        )
