"""Automated testability: score a feature's design for testability.

A feature is designed to support automated testability when its tests can
run without people, clocks, networks, or luck: unit, integration, and
end-to-end layers each have a coverage target, tests are deterministic, and
external dependencies are replaceable with fakes.
"""

from __future__ import annotations

from dataclasses import dataclass, field

LAYER_TARGETS = {"unit": 0.80, "integration": 0.60, "e2e": 0.30}
DETERMINISM_RULES = ("no wall-clock reads", "no unseeded randomness", "no live network")


@dataclass
class TestPlan:
    """The automated-test plan for one feature."""

    feature_id: str
    coverage: dict[str, float] = field(default_factory=dict)
    determinism: dict[str, bool] = field(default_factory=dict)
    dependencies_mocked: list[str] = field(default_factory=list)
    external_dependencies: list[str] = field(default_factory=list)

    def findings(self) -> list[str]:
        """Return every testability defect; an empty list means testable."""
        out: list[str] = []
        for layer, target in LAYER_TARGETS.items():
            got = self.coverage.get(layer, 0.0)
            if got < target:
                out.append(
                    f"{layer} coverage {got:.0%} is below the {target:.0%} target"
                )
        for rule in DETERMINISM_RULES:
            if not self.determinism.get(rule, False):
                out.append(f"not deterministic: {rule}")
        for dep in self.external_dependencies:
            if dep not in self.dependencies_mocked:
                out.append(f"external dependency is not mocked: {dep}")
        return out

    def score(self) -> int:
        """Testability score from 0 to 100; 100 means fully testable."""
        checks = len(LAYER_TARGETS) + len(DETERMINISM_RULES)
        checks += max(len(self.external_dependencies), 1)
        passed = 0
        for layer, target in LAYER_TARGETS.items():
            if self.coverage.get(layer, 0.0) >= target:
                passed += 1
        for rule in DETERMINISM_RULES:
            if self.determinism.get(rule, False):
                passed += 1
        if self.external_dependencies:
            passed += sum(
                1 for dep in self.external_dependencies if dep in self.dependencies_mocked
            )
        else:
            passed += 1
        return round(100 * passed / checks)
