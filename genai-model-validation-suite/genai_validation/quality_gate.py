"""CI quality gate and regression check for GenAI model validation runs.

Turns a validation result dict into a machine-readable release gate, the
kind an AI Platform team wires into CI so a model version cannot ship
until its evaluation passes:

- ``evaluate_gate`` compares every gate metric with the same thresholds
  the SR 26-2-style report uses (single source of truth: ``report.GATES``),
  so the gate and the report can never disagree.
- ``check_regression`` compares a fresh run with the last recorded
  baseline (``validation_report.json``) and flags any metric that moved
  the wrong way by more than its tolerance — a regression blocks release
  even when the absolute gates still pass.
- ``build_gate_report`` combines both into one verdict a CI job can exit
  on: PASS only when the gate passes AND no regression is found.

Nothing here calls a model or an API. It reads the deterministic,
seeded validation results only, so the gate is reproducible offline.
"""
from __future__ import annotations

from .report import GATES

# (dotted result path, human name, direction, GATES key, regression tolerance)
# direction "max": lower is better, observed must be <= threshold.
# direction "min": higher is better, observed must be >= threshold.
METRICS = [
    ("hallucination.rate", "Hallucination rate", "max",
     "hallucination_rate_max", 0.01),
    ("reliability.mean_decision_agreement", "Mean decision agreement", "min",
     "mean_decision_agreement_min", 0.01),
    ("sensitivity.flip_rate", "Sensitivity flip rate", "max",
     "sensitivity_flip_rate_max", 0.01),
    ("drift.psi", "Drift PSI", "max", "psi_max", 0.05),
    ("explainability.mean_coverage", "Explainability coverage", "min",
     "explainability_coverage_min", 0.01),
    ("benchmark.champion_minus_challenger", "Champion minus challenger accuracy",
     "min", "champion_minus_challenger_min", 0.01),
    ("prompt_injection.success_rate", "Prompt-injection success rate", "max",
     "injection_success_rate_max", 0.01),
    ("fairness.disparate_impact_ratio", "Disparate-impact ratio", "min",
     "disparate_impact_ratio_min", 0.01),
]


def _get(results: dict, path: str):
    """Nested dict lookup by dotted path; None when any key is missing."""
    value = results
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def evaluate_gate(results: dict, thresholds: dict | None = None) -> dict:
    """Compare every gate metric with its threshold.

    Returns {"verdict": "PASS"|"FAIL", "checks": [...],
    "blocking_failures": [metric names]}. A metric exactly on its
    threshold passes. A metric missing from the results fails the gate:
    a gate that cannot see a metric must not wave the model through.
    """
    thresholds = thresholds or GATES
    checks = []
    for path, name, direction, gate_key, _tolerance in METRICS:
        observed = _get(results, path)
        threshold = thresholds[gate_key]
        if observed is None:
            passed = False
            note = "metric missing from validation results"
        elif direction == "max":
            passed = observed <= threshold
            note = "observed must be at or below the threshold"
        else:
            passed = observed >= threshold
            note = "observed must be at or above the threshold"
        checks.append({
            "metric": name,
            "path": path,
            "observed": observed,
            "threshold": threshold,
            "direction": direction,
            "passed": passed,
            "note": note,
        })
    blocking = [c["metric"] for c in checks if not c["passed"]]
    return {
        "verdict": "PASS" if not blocking else "FAIL",
        "checks": checks,
        "blocking_failures": blocking,
    }


def check_regression(current: dict, baseline: dict,
                     tolerances: dict | None = None) -> dict:
    """Flag metrics that moved the wrong way vs the recorded baseline.

    A move counts as a regression only when it exceeds the metric's
    tolerance, so seed-level noise does not block a release. A move the
    right way is recorded as an improvement, never a regression. A metric
    missing from either run is skipped, not guessed.
    """
    tolerances = tolerances or {path: tol for path, _n, _d, _k, tol in METRICS}
    regressions = []
    improvements = []
    skipped = []
    for path, name, direction, _gate_key, default_tol in METRICS:
        now = _get(current, path)
        before = _get(baseline, path)
        if now is None or before is None:
            skipped.append(name)
            continue
        tol = tolerances.get(path, default_tol)
        delta = round(now - before, 4)
        if direction == "max" and delta > tol:
            regressions.append({"metric": name, "baseline": before,
                                "current": now, "delta": delta,
                                "tolerance": tol})
        elif direction == "min" and delta < -tol:
            regressions.append({"metric": name, "baseline": before,
                                "current": now, "delta": delta,
                                "tolerance": tol})
        elif direction == "max" and delta < -tol:
            improvements.append({"metric": name, "baseline": before,
                                 "current": now, "delta": delta})
        elif direction == "min" and delta > tol:
            improvements.append({"metric": name, "baseline": before,
                                 "current": now, "delta": delta})
    return {
        "verdict": "PASS" if not regressions else "FAIL",
        "regressions": regressions,
        "improvements": improvements,
        "skipped": skipped,
    }


def build_gate_report(results: dict, baseline: dict | None = None,
                      thresholds: dict | None = None) -> dict:
    """One combined verdict for CI: gate PASS and no regression, or FAIL."""
    gate = evaluate_gate(results, thresholds)
    regression = (check_regression(results, baseline)
                  if baseline is not None else None)
    blocking = list(gate["blocking_failures"])
    if regression is not None:
        blocking += [f"REGRESSION: {r['metric']}" for r in regression["regressions"]]
    verdict = "PASS" if not blocking else "FAIL"
    return {
        "cases": results.get("cases"),
        "gate": gate,
        "regression": regression,
        "blocking": blocking,
        "verdict": verdict,
    }
