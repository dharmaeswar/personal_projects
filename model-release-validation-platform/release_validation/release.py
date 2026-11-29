"""Continuous Release: staged rollout with automated engine validation.

A release moves through stages (dev -> staging -> production) only while
its quality gates hold. A gate failure at any stage stops the rollout and
rolls back every stage already promoted, so a bad engine version never
reaches production. Each stage records its own gate verdict for the audit
trail.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class StageResult:
    stage: str
    promoted: bool
    gate_passed: bool
    detail: str


@dataclass
class Release:
    model_id: str
    version: str
    stages: list = field(default_factory=lambda: ["dev", "staging", "production"])
    promoted_stages: list = field(default_factory=list)
    history: list = field(default_factory=list)
    rolled_back: bool = False

    def promote(self, stage: str, gate_passed: bool, detail: str) -> StageResult:
        """Attempt one stage. A failed gate stops the release and rolls back."""
        result = StageResult(stage, gate_passed, gate_passed, detail)
        self.history.append(result)
        if gate_passed:
            self.promoted_stages.append(stage)
        else:
            self.rollback()
        return result

    def rollback(self) -> None:
        """Undo every promotion so far; the previous version stays live."""
        self.promoted_stages = []
        self.rolled_back = True

    def status(self) -> dict:
        return {
            "model_id": self.model_id,
            "version": self.version,
            "promoted_stages": list(self.promoted_stages),
            "rolled_back": self.rolled_back,
            "in_production": "production" in self.promoted_stages,
            "history": [
                {"stage": h.stage, "promoted": h.promoted,
                 "gate_passed": h.gate_passed, "detail": h.detail}
                for h in self.history
            ],
        }


def run_release(model_id: str, version: str, gate_results: dict[str, bool],
                gate_details: dict[str, str] | None = None) -> dict:
    """Run the staged release, feeding each stage its gate verdict.

    ``gate_results`` maps stage name -> whether that stage's engine
    validation passed. A missing stage counts as a failed gate.
    """
    release = Release(model_id, version)
    details = gate_details or {}
    for stage in release.stages:
        passed = gate_results.get(stage, False)
        release.promote(stage, passed,
                        details.get(stage, "gate passed" if passed else "gate failed"))
        if not passed:
            break
    return release.status()
