"""Design specs: a feature's technical design, traced to requirements.

A Senior Software Engineer leads a medium-complexity feature from technical
design through completion. The design spec is the contract for that work:
every requirement is traced to acceptance criteria, the architecture fit is
named, and the effort estimate is on the record before build starts.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DesignSpec:
    """One feature's technical design, as reviewed before build starts."""

    feature_id: str
    title: str
    requirements: list[str] = field(default_factory=list)
    acceptance_criteria: dict[str, list[str]] = field(default_factory=dict)
    architecture_notes: str = ""
    effort_days: int | None = None
    reviewer: str = ""
    approved: bool = False

    def validate(self) -> list[str]:
        """Return every design defect; an empty list means the spec is sound."""
        findings: list[str] = []
        if not self.requirements:
            findings.append("no requirements recorded")
        if not self.title.strip():
            findings.append("title is empty")
        for req in self.requirements:
            criteria = self.acceptance_criteria.get(req, [])
            if not criteria:
                findings.append(f"requirement has no acceptance criteria: {req}")
        for req in self.acceptance_criteria:
            if req not in self.requirements:
                findings.append(f"acceptance criteria trace to no requirement: {req}")
        if not self.architecture_notes.strip():
            findings.append("architecture fit is not described")
        if self.effort_days is None or self.effort_days <= 0:
            findings.append("effort estimate is missing or not positive")
        return findings

    def approve(self, reviewer: str) -> None:
        """Approve the spec only when validation is clean."""
        findings = self.validate()
        if findings:
            raise ValueError(
                "cannot approve a design with open findings: " + "; ".join(findings)
            )
        self.reviewer = reviewer
        self.approved = True

    def coverage(self) -> float:
        """Share of requirements with at least one acceptance criterion."""
        if not self.requirements:
            return 0.0
        traced = sum(
            1 for req in self.requirements if self.acceptance_criteria.get(req)
        )
        return traced / len(self.requirements)
