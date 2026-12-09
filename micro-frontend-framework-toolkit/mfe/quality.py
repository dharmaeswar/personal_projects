"""Quality gates: the framework's testing and type-safety strategy.

A tenant ships only when every gate passes: zero type errors, test
coverage at or above the floor, zero accessibility violations, and the
initial bundle inside budget. A gate that was never run counts as
failed — an unrun check can never silently pass a release.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_COVERAGE_FLOOR = 80


@dataclass
class QualityReport:
    passed: bool
    gates: dict[str, dict]
    blocking: list[str]

    def summary(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        lines = [f"quality gates: {status}"]
        for name, gate in self.gates.items():
            lines.append(f"  {name}: {'pass' if gate['passed'] else 'FAIL'} — {gate['detail']}")
        return "\n".join(lines)


class QualityGate:
    """Evaluate the four release gates for one tenant build."""

    def __init__(self, coverage_floor: int = DEFAULT_COVERAGE_FLOOR) -> None:
        self.coverage_floor = coverage_floor

    def evaluate(
        self,
        *,
        type_errors: int | None,
        coverage_pct: float | None,
        a11y_violations: list[str] | None,
        bundle_within_budget: bool | None,
    ) -> QualityReport:
        gates: dict[str, dict] = {}
        blocking: list[str] = []

        if type_errors is None:
            gates["typecheck"] = {"passed": False, "detail": "typecheck was not run"}
            blocking.append("typecheck was not run")
        elif type_errors == 0:
            gates["typecheck"] = {"passed": True, "detail": "0 type errors"}
        else:
            gates["typecheck"] = {
                "passed": False,
                "detail": f"{type_errors} type errors",
            }
            blocking.append(f"{type_errors} type errors")

        if coverage_pct is None:
            gates["coverage"] = {"passed": False, "detail": "coverage was not measured"}
            blocking.append("coverage was not measured")
        elif coverage_pct >= self.coverage_floor:
            gates["coverage"] = {
                "passed": True,
                "detail": f"{coverage_pct}% >= {self.coverage_floor}% floor",
            }
        else:
            gates["coverage"] = {
                "passed": False,
                "detail": f"{coverage_pct}% below {self.coverage_floor}% floor",
            }
            blocking.append(f"coverage {coverage_pct}% below floor {self.coverage_floor}%")

        if a11y_violations is None:
            gates["accessibility"] = {"passed": False, "detail": "a11y check was not run"}
            blocking.append("a11y check was not run")
        elif not a11y_violations:
            gates["accessibility"] = {"passed": True, "detail": "0 violations"}
        else:
            gates["accessibility"] = {
                "passed": False,
                "detail": f"{len(a11y_violations)} violations",
            }
            blocking.extend(a11y_violations)

        if bundle_within_budget is None:
            gates["bundle_budget"] = {"passed": False, "detail": "build was not run"}
            blocking.append("build was not run")
        elif bundle_within_budget:
            gates["bundle_budget"] = {"passed": True, "detail": "within budget"}
        else:
            gates["bundle_budget"] = {"passed": False, "detail": "over budget"}
            blocking.append("bundle over budget")

        return QualityReport(passed=not blocking, gates=gates, blocking=blocking)
