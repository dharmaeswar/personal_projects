"""Release readiness: the gate that decides whether a feature may ship."""

from __future__ import annotations

from dataclasses import dataclass, field

from .ai_verification import GeneratedChange
from .design import DesignSpec
from .testability import TestPlan

TESTABILITY_MIN_SCORE = 80


@dataclass
class ReleaseGate:
    """All the evidence a release decision needs, in one place."""

    feature_id: str
    design: DesignSpec
    test_plan: TestPlan
    generated_changes: list[GeneratedChange] = field(default_factory=list)
    docs_complete: bool = False
    approvals: list[str] = field(default_factory=list)

    def verdict(self) -> tuple[str, list[str]]:
        """Return (ALLOW | BLOCK, reasons). BLOCK names every open item."""
        reasons: list[str] = []
        for finding in self.design.validate():
            reasons.append(f"design: {finding}")
        if not self.design.approved:
            reasons.append("design: not approved by a reviewer")
        testability = self.test_plan.findings()
        if testability:
            reasons.extend(f"testability: {item}" for item in testability)
        if self.test_plan.score() < TESTABILITY_MIN_SCORE:
            reasons.append(
                f"testability: score {self.test_plan.score()} is below {TESTABILITY_MIN_SCORE}"
            )
        for change in self.generated_changes:
            for finding in change.verify():
                reasons.append(f"ai-generated code {change.change_id}: {finding}")
        if not self.docs_complete:
            reasons.append("documentation: design and release notes are incomplete")
        if not self.approvals:
            reasons.append("approvals: no reviewer approval recorded")
        return ("ALLOW", []) if not reasons else ("BLOCK", reasons)
