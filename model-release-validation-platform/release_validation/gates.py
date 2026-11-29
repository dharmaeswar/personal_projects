"""Quality gates: pass/fail thresholds and regression detection.

A release candidate passes only when every gate holds: overall eval pass
rate, per-workflow minimums, API validation clean, and no regression
against the baseline version beyond the allowed drop. A gate failure names
the exact check that failed so the release stops with a reason, not a
vague red light.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Gate:
    name: str
    passed: bool
    detail: str


def evaluate_gates(eval_report: dict, api_report: dict,
                   baseline_pass_rate: float,
                   overall_min: float = 0.90,
                   workflow_min: float = 0.75,
                   max_regression: float = 0.05) -> dict:
    """Evaluate every quality gate for one release candidate."""
    gates: list[Gate] = []
    overall = eval_report["overall_pass_rate"]
    gates.append(Gate(
        "overall-eval-pass-rate", overall >= overall_min,
        f"overall pass rate {overall:.2%} vs minimum {overall_min:.0%}"))
    for workflow, rate in sorted(eval_report["workflow_pass_rates"].items()):
        gates.append(Gate(
            f"workflow-{workflow}-pass-rate", rate >= workflow_min,
            f"{workflow} pass rate {rate:.2%} vs minimum {workflow_min:.0%}"))
    gates.append(Gate(
        "api-validation-clean", not api_report["failed"],
        "all API checks passed" if not api_report["failed"]
        else f"{len(api_report['failed'])} API check(s) failed: "
             + "; ".join(f["check"] for f in api_report["failed"])))
    drop = baseline_pass_rate - overall
    gates.append(Gate(
        "no-regression-vs-baseline", drop <= max_regression,
        f"pass rate {overall:.2%} vs baseline {baseline_pass_rate:.2%} "
        f"(drop {drop:.2%}, allowed {max_regression:.0%})"))
    failed = [g for g in gates if not g.passed]
    return {
        "model_id": eval_report["model_id"],
        "version": eval_report["version"],
        "passed": not failed,
        "gates": [{"name": g.name, "passed": g.passed, "detail": g.detail}
                  for g in gates],
        "failed_gates": [{"name": g.name, "detail": g.detail} for g in failed],
    }
