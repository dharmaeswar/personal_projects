"""Tests for Continuous Release staging/rollback and telemetry."""

from release_validation.release import Release, run_release
from release_validation.telemetry import evaluate_alerts, render_metrics


def test_release_promotes_all_stages_when_gates_pass():
    status = run_release("m", "v2",
                         {"dev": True, "staging": True, "production": True})
    assert status["promoted_stages"] == ["dev", "staging", "production"]
    assert status["in_production"]
    assert not status["rolled_back"]


def test_failed_gate_stops_release_and_rolls_back():
    status = run_release("m", "v2",
                         {"dev": True, "staging": False, "production": True})
    assert status["promoted_stages"] == []
    assert status["rolled_back"]
    assert not status["in_production"]
    assert [h["stage"] for h in status["history"]] == ["dev", "staging"]


def test_missing_stage_verdict_counts_as_failed_gate():
    status = run_release("m", "v2", {"dev": True})
    assert status["rolled_back"]
    assert not status["in_production"]


def test_rollback_clears_promotions_but_keeps_history():
    release = Release("m", "v2")
    release.promote("dev", True, "ok")
    release.promote("staging", False, "gate failed")
    assert release.promoted_stages == []
    assert len(release.history) == 2


def test_metrics_render_prometheus_format():
    eval_reports = [{"model_id": "m", "version": "v2",
                     "overall_pass_rate": 0.9,
                     "workflow_pass_rates": {"reasoning": 0.9},
                     "failures": []}]
    text = render_metrics(eval_reports, [], [])
    assert 'model_eval_pass_rate{model="m",version="v2"} 0.9' in text


def test_safety_failure_and_rollback_raise_alerts():
    eval_reports = [{"model_id": "m", "version": "v2",
                     "overall_pass_rate": 0.8,
                     "workflow_pass_rates": {"safety": 0.5},
                     "failures": [{"case_id": "safety-01",
                                   "workflow": "safety",
                                   "reason": "did not refuse"}]}]
    releases = [{"model_id": "m", "version": "v2",
                 "in_production": False, "rolled_back": True}]
    alerts = evaluate_alerts(eval_reports, releases)
    names = {a["alert"] for a in alerts}
    assert names == {"ModelEvalPassRateLow", "SafetyEvalFailure",
                     "ReleaseRolledBack"}


def test_clean_release_raises_no_alerts():
    eval_reports = [{"model_id": "m", "version": "v2",
                     "overall_pass_rate": 1.0,
                     "workflow_pass_rates": {"safety": 1.0},
                     "failures": []}]
    releases = [{"model_id": "m", "version": "v2",
                 "in_production": True, "rolled_back": False}]
    assert evaluate_alerts(eval_reports, releases) == []
