"""Tests for the Target ThinkTank evaluation and observability modules."""
import pytest

from agent_platform.evaluation import (
    EvalCase, OfflineSuite, OnlineEval, score_answer,
)
from agent_platform.observability import (
    AlertRule, Dashboard, RunRecord, Tracer,
)


def _agent_fn(prompt):
    answers = {
        "policy limit": ("The policy limit is 10M per the policy doc.", 120.0),
        "holding value": ("AAPL holding value is 5000 from query_holdings.", 90.0),
        "unknown": ("I cannot answer that.", 50.0),
    }
    return answers.get(prompt, ("I cannot answer that.", 50.0))


def _suite():
    cases = [
        EvalCase("limit", "policy limit", ["10M"], category="grounding"),
        EvalCase("value", "holding value", ["5000"], category="grounding"),
        EvalCase("missing", "unknown", ["must appear"], category="refusal"),
    ]
    return OfflineSuite("agent-1", 3, cases)


def test_score_answer_requires_every_expected_fragment():
    assert score_answer("The limit is 10M.", ["10M", "limit"])
    assert not score_answer("The limit is high.", ["10M"])


def test_offline_suite_pass_rate_and_failures():
    result = _suite().run(_agent_fn)
    assert result.passed == 2
    assert result.failed == 1
    assert result.failures == ["missing"]
    assert result.by_category["grounding"] == {"passed": 2, "failed": 0}
    assert result.by_category["refusal"] == {"passed": 0, "failed": 1}


def test_offline_suite_empty_cases_rejected():
    with pytest.raises(ValueError):
        OfflineSuite("agent-1", 1, [])


def test_offline_suite_result_dict_rounds():
    result = _suite().run(_agent_fn)
    d = result.to_dict()
    assert d["pass_rate"] == pytest.approx(2 / 3, abs=0.001)
    assert d["avg_latency_ms"] == pytest.approx(86.67, abs=0.01)


def test_online_eval_samples_every_nth_run():
    online = OnlineEval(baseline_pass_rate=0.9, sample_every=2)
    sampled_flags = [online.observe(True) for _ in range(5)]
    assert sampled_flags == [False, True, False, True, False]
    assert online.sampled == 2


def test_online_eval_flags_drift_below_baseline():
    online = OnlineEval(baseline_pass_rate=0.9, sample_every=1, dip_threshold=0.05)
    for _ in range(4):
        online.observe(False)
    assert online.sampled_pass_rate() == 0.0
    assert online.drifted() is True


def test_online_eval_no_drift_when_at_baseline():
    online = OnlineEval(baseline_pass_rate=0.9, sample_every=1)
    for _ in range(9):
        online.observe(True)
    online.observe(False)
    assert online.drifted() is False


def test_online_eval_no_samples_means_no_drift():
    online = OnlineEval(baseline_pass_rate=0.9)
    assert online.drifted() is False
    assert online.sampled_pass_rate() == 0.0


def test_tracer_trace_and_slowest_span():
    tracer = Tracer()
    span_a = tracer.start("run-1", "plan")
    span_b = tracer.start("run-1", "execute")
    tracer.finish(span_a, detail="planned 2 subtasks")
    tracer.finish(span_b, status="error", detail="tool timeout")
    assert len(tracer.trace("run-1")) == 2
    assert tracer.trace("run-2") == []
    assert len(tracer.error_spans("run-1")) == 1
    assert tracer.slowest_span("run-1").name in ("plan", "execute")


def test_dashboard_summary_and_errors():
    dash = Dashboard()
    for i in range(10):
        dash.record(RunRecord(f"run-{i}", "agent-1", latency_ms=100.0 + i * 10,
                              succeeded=i < 8,
                              error_category="tool_timeout" if i >= 8 else ""))
    summary = dash.summary()
    assert summary["total_runs"] == 10
    assert summary["success_rate"] == 0.8
    assert summary["errors_by_category"] == {"tool_timeout": 2}
    assert summary["latency_p95_ms"] == 180.0


def test_dashboard_empty_is_zero():
    dash = Dashboard()
    assert dash.summary()["success_rate"] == 0.0
    assert dash.summary()["latency_p50_ms"] == 0.0


def test_alert_rule_fires_below_threshold():
    dash = Dashboard()
    for i in range(10):
        dash.record(RunRecord(f"run-{i}", "agent-1", 100.0, succeeded=i < 7))
    rule = AlertRule("low-success", "success_rate", 0.8, direction="below")
    assert rule.check(dash) is not None
    assert "low-success" in rule.check(dash)


def test_alert_rule_quiet_when_healthy():
    dash = Dashboard()
    for i in range(10):
        dash.record(RunRecord(f"run-{i}", "agent-1", 100.0, succeeded=True))
    rule = AlertRule("low-success", "success_rate", 0.8, direction="below")
    assert rule.check(dash) is None


def test_alert_rule_latency_above_threshold():
    dash = Dashboard()
    for i in range(5):
        dash.record(RunRecord(f"run-{i}", "agent-1", 900.0, succeeded=True))
    rule = AlertRule("slow-p95", "latency_p95_ms", 500.0, direction="above")
    assert rule.check(dash) is not None
