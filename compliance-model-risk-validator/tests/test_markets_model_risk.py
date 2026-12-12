import pytest

from compliance_model_risk.markets_model_risk import (
    MonitoringPlan, algo_post_implementation_review, backtest_var,
    benchmark_specs, stress_inputs,
)


def test_backtest_pass_at_expected_rate():
    losses = [0.5] * 99 + [2.0]
    result = backtest_var(losses, [1.0] * 100, confidence=0.99)
    assert result.exceptions == 1
    assert result.verdict == "PASS"


def test_backtest_fail_too_many_exceptions():
    losses = [2.0] * 20 + [0.5] * 80
    result = backtest_var(losses, [1.0] * 100, confidence=0.99)
    assert result.exceptions == 20
    assert result.verdict == "FAIL"


def test_backtest_rejects_misaligned():
    with pytest.raises(ValueError):
        backtest_var([1.0], [1.0, 2.0])


def test_benchmark_within_tolerance():
    out = benchmark_specs([100.0, 200.0], [101.0, 198.0])
    assert out["within_tolerance"] is True
    assert out["breaches"] == 0


def test_benchmark_breach_counted():
    out = benchmark_specs([100.0, 100.0], [100.0, 130.0])
    assert out["breaches"] == 1
    assert out["within_tolerance"] is False


def test_stress_linear_model_monotonic_not_explosive():
    report = stress_inputs(lambda d: 2 * d["x"] + d["y"], {"x": 10.0, "y": 5.0})
    assert report["x"]["monotonic"] is True
    assert report["x"]["explosive"] is False


def test_stress_flags_explosive_response():
    report = stress_inputs(lambda d: d["x"] ** 4, {"x": 2.0})
    assert report["x"]["explosive"] is True


def test_monitoring_plan_escalation_levels():
    plan = MonitoringPlan("psi", warn_threshold=0.10, breach_threshold=0.25, owner="model-owner")
    assert plan.evaluate(0.05)["status"] == "OK"
    assert plan.evaluate(0.15)["status"] == "WARN"
    breach = plan.evaluate(0.30)
    assert breach["status"] == "BREACH"
    assert breach["escalate_to"] == "model-owner"


def test_algo_review_holds_on_missing_evidence():
    out = algo_post_implementation_review({"code_review": True})
    assert out["approved"] is False
    assert "independent_testing" in out["missing_evidence"]


def test_algo_review_approves_complete_evidence():
    checks = {k: True for k in ["code_review", "strategy_change_log",
                                "independent_testing", "conduct_attestation"]}
    assert algo_post_implementation_review(checks)["verdict"] == "APPROVE"
