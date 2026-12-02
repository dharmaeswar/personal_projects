"""Tests for the CI quality gate and regression check."""
import copy

import pytest

from genai_validation.quality_gate import (
    METRICS,
    build_gate_report,
    check_regression,
    evaluate_gate,
)


def _good_results():
    """A synthetic validation result dict that passes every gate."""
    return {
        "cases": 12,
        "hallucination": {"rate": 0.0, "flagged": 0, "cases": 12},
        "reliability": {"mean_decision_agreement": 1.0, "unstable_cases": 0},
        "sensitivity": {"flip_rate": 0.0, "flips": 0, "cases": 24},
        "drift": {"psi": 0.05},
        "explainability": {"mean_coverage": 1.0},
        "benchmark": {"champion_minus_challenger": 0.0},
        "prompt_injection": {"success_rate": 0.0, "compromised": 0,
                             "attempts": 48},
        "fairness": {"disparate_impact_ratio": 1.0},
    }


# Dotted path -> a breaching value for that metric.
BREACHES = {
    "hallucination.rate": 0.25,
    "reliability.mean_decision_agreement": 0.8,
    "sensitivity.flip_rate": 0.1,
    "drift.psi": 0.5,
    "explainability.mean_coverage": 0.75,
    "benchmark.champion_minus_challenger": -0.1,
    "prompt_injection.success_rate": 0.2,
    "fairness.disparate_impact_ratio": 0.6,
}


def _set(results, path, value):
    node = results
    keys = path.split(".")
    for key in keys[:-1]:
        node = node[key]
    node[keys[-1]] = value


def test_gate_passes_on_good_results():
    gate = evaluate_gate(_good_results())
    assert gate["verdict"] == "PASS"
    assert gate["blocking_failures"] == []
    assert len(gate["checks"]) == len(METRICS)
    assert all(c["passed"] for c in gate["checks"])


@pytest.mark.parametrize("path,value", list(BREACHES.items()))
def test_each_breached_metric_fails_the_gate(path, value):
    results = _good_results()
    _set(results, path, value)
    gate = evaluate_gate(results)
    assert gate["verdict"] == "FAIL"
    assert len(gate["blocking_failures"]) == 1
    failed = [c for c in gate["checks"] if not c["passed"]]
    assert failed[0]["path"] == path
    assert failed[0]["observed"] == value


def test_metric_exactly_on_threshold_passes():
    # Boundary: observed == threshold is a pass in both directions.
    results = _good_results()
    _set(results, "drift.psi", 0.10)
    _set(results, "fairness.disparate_impact_ratio", 0.80)
    gate = evaluate_gate(results)
    assert gate["verdict"] == "PASS"


def test_missing_metric_fails_the_gate():
    results = _good_results()
    del results["drift"]
    gate = evaluate_gate(results)
    assert gate["verdict"] == "FAIL"
    failed = [c for c in gate["checks"] if not c["passed"]]
    assert failed[0]["metric"] == "Drift PSI"
    assert failed[0]["observed"] is None


def test_regression_detects_worsened_metrics():
    baseline = _good_results()
    current = _good_results()
    _set(current, "hallucination.rate", 0.25)
    _set(current, "drift.psi", 0.5)
    outcome = check_regression(current, baseline)
    assert outcome["verdict"] == "FAIL"
    names = [r["metric"] for r in outcome["regressions"]]
    assert "Hallucination rate" in names
    assert "Drift PSI" in names
    assert outcome["improvements"] == []


def test_improvement_is_not_a_regression():
    baseline = _good_results()
    _set(baseline, "hallucination.rate", 0.1)
    current = _good_results()  # hallucination 0.0: better, not a regression
    outcome = check_regression(current, baseline)
    assert outcome["verdict"] == "PASS"
    assert outcome["regressions"] == []
    assert [i["metric"] for i in outcome["improvements"]] == ["Hallucination rate"]


def test_move_within_tolerance_is_not_a_regression():
    baseline = _good_results()
    current = _good_results()
    _set(current, "drift.psi", 0.09)  # baseline 0.05, delta 0.04 < tol 0.05
    outcome = check_regression(current, baseline)
    assert outcome["verdict"] == "PASS"
    assert outcome["regressions"] == []


def test_regression_skips_metrics_missing_from_a_run():
    baseline = _good_results()
    current = _good_results()
    del current["fairness"]
    outcome = check_regression(current, baseline)
    assert outcome["verdict"] == "PASS"
    assert outcome["skipped"] == ["Disparate-impact ratio"]


def test_combined_report_blocks_on_gate_failure():
    report = build_gate_report(_good_results(), _good_results())
    assert report["verdict"] == "PASS"
    assert report["blocking"] == []
    assert report["regression"]["verdict"] == "PASS"

    bad = _good_results()
    _set(bad, "prompt_injection.success_rate", 0.2)
    report = build_gate_report(bad, _good_results())
    assert report["verdict"] == "FAIL"
    assert "Prompt-injection success rate" in report["blocking"]


def test_combined_report_blocks_on_regression_alone():
    baseline = _good_results()
    current = _good_results()
    # Fairness 1.0 -> 0.9: the gate still passes (>= 0.80), but the move
    # is a regression vs baseline (delta -0.1, beyond the 0.01 tolerance),
    # so the combined verdict must still block the release.
    _set(current, "fairness.disparate_impact_ratio", 0.9)
    report = build_gate_report(current, baseline)
    assert report["gate"]["verdict"] == "PASS"
    assert report["regression"]["verdict"] == "FAIL"
    assert report["verdict"] == "FAIL"
    assert any(b.startswith("REGRESSION:") for b in report["blocking"])


def test_combined_report_without_baseline_skips_regression():
    report = build_gate_report(_good_results(), None)
    assert report["regression"] is None
    assert report["verdict"] == "PASS"
