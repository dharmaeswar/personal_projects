"""Release gate (TRADE flavour): run every HIL scenario, gate the release.

The automation that tests, releases, and deploys vehicle software must give
one unambiguous verdict: PASS only if every scenario passes. A failed
scenario blocks the release and the report says exactly which one and why.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .hil import ScenarioResult, run_all


@dataclass
class ReleaseReport:
    version: str
    passed: bool
    scenarios: list = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "version": self.version,
            "verdict": "PASS" if self.passed else "FAIL",
            "scenarios_run": len(self.scenarios),
            "scenarios_passed": sum(1 for s in self.scenarios if s.passed),
            "failed": [s.name for s in self.scenarios if not s.passed],
        }


def run_release(version: str) -> ReleaseReport:
    scenarios = run_all()
    passed = all(s.passed for s in scenarios)
    return ReleaseReport(version=version, passed=passed, scenarios=scenarios)
