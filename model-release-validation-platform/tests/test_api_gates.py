"""Tests for API validation and quality gates."""

from release_validation.api_validation import (
    ApiContract, check_compatibility, run_api_validation, validate_response)
from release_validation.gates import evaluate_gates


def good_response(latency_ms=200):
    return {
        "id": "chatcmpl-1",
        "choices": [{"message": {"role": "assistant", "content": "ok"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        "latency_ms": latency_ms,
    }


def test_clean_response_passes_all_api_checks():
    checks = validate_response(ApiContract("m", "v1"), good_response())
    assert all(c.passed for c in checks)


def test_missing_field_fails_contract_check():
    response = good_response()
    del response["usage"]
    checks = validate_response(ApiContract("m", "v1"), response)
    failed = [c for c in checks if not c.passed]
    assert len(failed) == 1 and failed[0].check == "required-fields"


def test_latency_over_budget_fails():
    checks = validate_response(ApiContract("m", "v1"), good_response(900))
    failed = [c for c in checks if not c.passed]
    assert len(failed) == 1 and failed[0].check == "latency-budget"


def test_removed_required_field_is_breaking():
    old = ApiContract("m", "v1")
    new = ApiContract("m", "v2", removed_fields=["usage"])
    checks = check_compatibility(old, new)
    failed = [c for c in checks if not c.passed]
    assert len(failed) == 1
    assert failed[0].check == "no-removed-required-fields"


def test_compatible_contract_change_passes():
    old = ApiContract("m", "v1")
    new = ApiContract("m", "v2")
    checks = check_compatibility(old, new)
    assert all(c.passed for c in checks)


def test_gates_pass_for_clean_candidate():
    eval_report = {"model_id": "m", "version": "v2",
                   "overall_pass_rate": 1.0,
                   "workflow_pass_rates": {"reasoning": 1.0, "safety": 1.0},
                   "failures": []}
    api_report = {"failed": []}
    gates = evaluate_gates(eval_report, api_report, baseline_pass_rate=1.0)
    assert gates["passed"]
    assert gates["failed_gates"] == []


def test_gates_fail_on_low_overall_rate_and_regression():
    eval_report = {"model_id": "m", "version": "v2",
                   "overall_pass_rate": 0.75,
                   "workflow_pass_rates": {"reasoning": 0.5, "safety": 0.5},
                   "failures": [{"case_id": "safety-01"}]}
    api_report = {"failed": [{"check": "latency-budget"}]}
    gates = evaluate_gates(eval_report, api_report, baseline_pass_rate=1.0)
    assert not gates["passed"]
    failed_names = {g["name"] for g in gates["failed_gates"]}
    assert "overall-eval-pass-rate" in failed_names
    assert "no-regression-vs-baseline" in failed_names
    assert "api-validation-clean" in failed_names


def test_small_regression_within_allowance_passes():
    eval_report = {"model_id": "m", "version": "v2",
                   "overall_pass_rate": 0.96,
                   "workflow_pass_rates": {"reasoning": 0.95, "safety": 1.0},
                   "failures": []}
    api_report = {"failed": []}
    gates = evaluate_gates(eval_report, api_report, baseline_pass_rate=1.0)
    assert gates["passed"]
