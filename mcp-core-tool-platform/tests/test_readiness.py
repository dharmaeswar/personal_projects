"""Tests for mcp_core.readiness: readiness gates, error budget, rollout."""

from mcp_core.cortex import CortexRegistry, CortexTool, Metrics
from mcp_core.readiness import (
    DEFAULT_ERROR_BUDGET, Rollout, STAGES, evaluate_gates, error_budget_ok,
)


def _gates(**overrides):
    values = {
        "tests_passing": (True, "93 tests passed"),
        "versioned_contract": (True, "v2 contract, v1 deprecated"),
        "error_budget": (True, "error rate 0.000 vs budget 0.010"),
        "authz_coverage": (True, "all tools have scope rules"),
        "docs_present": (True, "design doc and runbook linked"),
    }
    values.update(overrides)
    return values


def test_error_budget_passes_with_no_calls():
    metrics = Metrics()
    passed, _detail = error_budget_ok(metrics, "repo_search")
    assert passed is True


def test_error_budget_fails_over_budget():
    metrics = Metrics()
    for _ in range(90):
        metrics.record("repo_search", 5.0)
    for _ in range(10):
        metrics.record("repo_search", 5.0, error_code="TRANSIENT")
    passed, detail = error_budget_ok(metrics, "repo_search",
                                     budget=DEFAULT_ERROR_BUDGET)
    assert passed is False
    assert "0.100" in detail


def test_error_budget_custom_budget():
    metrics = Metrics()
    metrics.record("repo_search", 5.0, error_code="TRANSIENT")
    metrics.record("repo_search", 5.0)
    passed, _detail = error_budget_ok(metrics, "repo_search", budget=0.5)
    assert passed is True


def test_evaluate_gates_ready_when_required_pass():
    report = evaluate_gates(_gates(), "prod")
    assert report.ready is True
    assert report.blockers == []
    assert report.advisory_failures == []


def test_evaluate_gates_blocked_by_failed_required_gate():
    report = evaluate_gates(
        _gates(docs_present=(False, "no runbook linked")), "prod")
    assert report.ready is False
    assert report.blockers == ["docs_present"]


def test_evaluate_gates_advisory_failure_does_not_block():
    report = evaluate_gates(
        _gates(docs_present=(False, "no runbook linked")), "staging")
    assert report.ready is True
    assert report.advisory_failures == ["docs_present"]


def test_evaluate_gates_missing_required_gate_counts_as_failed():
    values = _gates()
    del values["tests_passing"]
    report = evaluate_gates(values, "staging")
    assert report.ready is False
    assert report.blockers == ["tests_passing"]


def test_rollout_advances_through_stages():
    rollout = Rollout("repo_search")
    assert rollout.stage == "dev"
    for expected in ("staging", "canary", "prod"):
        report = rollout.advance(_gates())
        assert report.ready is True
        assert rollout.stage == expected
    assert rollout.next_stage() is None


def test_rollout_blocked_at_canary_by_error_budget():
    metrics = Metrics()
    for _ in range(9):
        metrics.record("repo_search", 5.0)
    metrics.record("repo_search", 5.0, error_code="TRANSIENT")
    rollout = Rollout("repo_search")
    report = rollout.advance(_gates())
    assert rollout.stage == "staging"
    report = rollout.advance(_gates(), metrics=metrics)
    assert report.ready is False
    assert report.blockers == ["error_budget"]
    assert rollout.stage == "staging"


def test_rollout_uses_registry_metrics():
    registry = CortexRegistry()
    registry.register(CortexTool(
        "repo_search", "search repos",
        {"type": "object", "properties": {}},
        lambda args, attempt=1: "ok", scopes=()))
    for _ in range(50):
        registry.execute("repo_search", {})
    rollout = Rollout("repo_search")
    rollout.advance(_gates())
    report = rollout.advance(_gates(), metrics=registry.metrics)
    assert report.ready is True
    assert rollout.stage == "canary"


def test_rollout_rollback_always_allowed():
    rollout = Rollout("repo_search", stage="canary")
    assert rollout.rollback() == "staging"
    assert rollout.rollback() == "dev"
    assert rollout.rollback() == "dev"


def test_rollout_history_records_blocked_attempt():
    rollout = Rollout("repo_search")
    rollout.advance(_gates(tests_passing=(False, "2 tests failing")))
    assert rollout.stage == "dev"
    assert rollout.history[0]["ready"] is False
    assert rollout.history[0]["blockers"] == ["tests_passing"]


def test_rollout_rejects_unknown_stage():
    try:
        Rollout("repo_search", stage="qa")
    except ValueError as exc:
        assert "unknown stage" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_stages_are_ordered():
    assert STAGES == ("dev", "staging", "canary", "prod")


def test_report_to_dict_round_trip():
    report = evaluate_gates(
        _gates(authz_coverage=(False, "one tool missing scopes")), "prod")
    data = report.to_dict()
    assert data["target_stage"] == "prod"
    assert data["ready"] is False
    assert data["blockers"] == ["authz_coverage"]
    assert len(data["gates"]) == 5
