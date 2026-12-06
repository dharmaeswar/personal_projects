"""Tests for the Kensho update: the LangGraph-style agent loop and the
Langfuse / Prometheus / Sentry-style observability module.

Covers: graph definition, plan/scaffold/validate/decide end to end,
the validate-fail -> re-plan retry (and the one-retry stop), unknown
ideas, nested trace spans and scores, Prometheus counter text, error
capture, and the new run_agent_loop JSON-RPC tool.
"""

import json

import pytest

from prototype_lab.agent_loop import (
    AgentLoop,
    graph_definition,
    plan_from_brief,
    validate_prototype,
)
from prototype_lab.agent_tools import Workbench
from prototype_lab.ideas import IdeaStore
from prototype_lab.observability import ErrorCapture, Metrics, Tracer
from prototype_lab.pipeline import FeedbackPipeline
from prototype_lab.scaffold import PrototypeStore

IDEA = {
    "slug": "devtool-error-explainer",
    "title": "Plain-language API error explainer",
    "problem": "Developers waste hours decoding cryptic API error codes.",
    "target_user": "Developers integrating a payments API for the first time",
    "hypothesis": "A plain-language explanation raises first-try success.",
    "success_metric": "70% complete a first charge without docs in 10 minutes",
}


def make_loop():
    ideas = IdeaStore()
    ideas.create(**IDEA)
    prototypes = PrototypeStore()
    pipeline = FeedbackPipeline()
    return AgentLoop(ideas, prototypes, pipeline), ideas, prototypes, pipeline


# --- graph definition ---

def test_graph_definition_nodes_and_edges():
    graph = graph_definition()
    assert graph["nodes"] == ["plan", "scaffold", "validate", "decide"]
    assert graph["edges"]["validate"] == ["decide", "plan"]
    assert graph["edges"]["decide"] == []


def test_plan_from_brief_is_deterministic_and_retry_changes_it():
    ideas = IdeaStore()
    idea = ideas.create(**IDEA)
    first = plan_from_brief(idea)
    again = plan_from_brief(idea)
    assert first == again
    retry = plan_from_brief(idea, attempt=1)
    assert retry["attempt"] == 1
    assert len(retry["pipeline_stages"]) < len(first["pipeline_stages"])
    assert retry["build_minutes"] < first["build_minutes"]


# --- agent loop end to end ---

def test_agent_loop_end_to_end_no_feedback_yet():
    loop, _, _, _ = make_loop()
    events, state = loop.run(IDEA["slug"])
    nodes = [e["node"] for e in events if e["type"] == "step-start"]
    assert nodes == ["plan", "scaffold", "validate", "decide"]
    assert state["status"] == "done"
    assert state["prototype_slug"] == "devtool-error-explainer-v1"
    assert state["problems"] == []
    assert state["decision"] == "not_enough_data"
    assert events[-1]["type"] == "run-finish"
    assert events[-1]["detail"]["status"] == "done"


def test_agent_loop_decide_iterate_with_good_feedback():
    loop, _, _, pipeline = make_loop()
    events, state = loop.run(IDEA["slug"])
    assert state["decision"] == "not_enough_data"
    # Feed 12 strong ratings, then run the loop's decide step again via
    # a second loop object sharing the same stores is not possible (the
    # idea already has a live prototype), so decide directly on metrics.
    rows = [{"user_id": f"u{i:02d}", "prototype_slug": state["prototype_slug"],
             "rating": r, "comment": "", "day": "2026-11-26"}
            for i, r in enumerate([5, 5, 4, 5, 4, 5, 4, 5, 5, 4, 5, 4])]
    pipeline.ingest_many(rows)
    from prototype_lab.feedback import decide
    decision, _ = decide(pipeline.metrics(state["prototype_slug"]))
    assert decision == "iterate"
    assert loop.metrics.get("agent_loop_decisions_not_enough_data_total") == 1


def test_agent_loop_retries_once_after_validation_failure(monkeypatch):
    import prototype_lab.agent_loop as loop_module
    loop, ideas, _, _ = make_loop()
    real_plan = loop_module.plan_from_brief

    def flaky_plan(idea, attempt=0):
        plan = real_plan(idea, attempt=attempt)
        if attempt == 0:
            # First plan asks for a route the scaffold never builds.
            plan = dict(plan, api_routes=plan["api_routes"] + ["DELETE /api/items"])
        return plan

    monkeypatch.setattr(loop_module, "plan_from_brief", flaky_plan)
    events, state = loop.run(IDEA["slug"])
    assert state["status"] == "done"
    assert state["attempt"] == 1
    assert state["problems"] == []
    assert loop.metrics.get("agent_loop_retries_total") == 1
    assert loop.errors.count() == 1
    assert loop.errors.events[0]["context"]["node"] == "validate"
    plan_starts = [e for e in events
                   if e["type"] == "step-start" and e["node"] == "plan"]
    assert len(plan_starts) == 2


def test_agent_loop_unknown_idea_raises():
    loop, _, _, _ = make_loop()
    with pytest.raises(ValueError, match="unknown idea"):
        loop.run("no-such-idea")


def test_agent_loop_records_trace_and_metrics():
    loop, _, _, _ = make_loop()
    loop.run(IDEA["slug"])
    assert loop.metrics.get("agent_loop_runs_total") == 1
    assert loop.metrics.get("agent_loop_retries_total") == 0
    assert loop.errors.count() == 0
    assert len(loop.tracer.spans) == 5  # root + 4 node spans
    root = [s for s in loop.tracer.spans.values() if s.parent_id is None]
    assert len(root) == 1 and root[0].status == "done"
    summary = loop.tracer.trace_summary(root[0])
    assert len(summary["spans"]) == 5
    assert summary["scores"][0]["name"] == "decision_confidence"


def test_validate_prototype_catches_missing_routes_and_stages():
    loop, ideas, prototypes, _ = make_loop()
    idea = ideas.get(IDEA["slug"])
    plan = plan_from_brief(idea)
    proto = prototypes.scaffold(idea, build_minutes=120)
    assert validate_prototype(plan, proto) == []
    proto.api_routes = []
    problems = validate_prototype(plan, proto)
    assert any("missing API routes" in p for p in problems)
    assert validate_prototype(plan, None) == ["no prototype was scaffolded"]


# --- observability ---

def test_tracer_nested_spans_and_score():
    tracer = Tracer()
    root = tracer.start_span("root")
    with tracer.span("child", parent=root) as child:
        child.set_output({"ok": True})
    tracer.end_span(root)
    assert tracer.spans[child.span_id].parent_id == root.span_id
    assert tracer.spans[child.span_id].status == "done"
    tracer.score(root, "quality", 0.9, "looks good")
    summary = tracer.trace_summary(root)
    assert len(summary["spans"]) == 2
    assert summary["scores"][0]["value"] == 0.9
    with pytest.raises(ValueError, match="must be a number"):
        tracer.score(root, "quality", "high")


def test_metrics_prometheus_text():
    metrics = Metrics()
    metrics.increment("agent_loop_runs_total")
    metrics.increment("agent_loop_runs_total", 2)
    assert metrics.get("agent_loop_runs_total") == 3
    text = metrics.render_prometheus()
    assert "# TYPE agent_loop_runs_total counter" in text
    assert "agent_loop_runs_total 3" in text
    with pytest.raises(ValueError):
        metrics.increment("bad", -1)


def test_error_capture_keeps_type_message_context():
    capture = ErrorCapture()
    capture.capture(ValueError("boom"), {"node": "validate"})
    assert capture.count() == 1
    event = capture.events[0]
    assert event["type"] == "ValueError" and event["message"] == "boom"
    assert event["context"]["node"] == "validate"


# --- JSON-RPC tool ---

def test_agent_tool_run_agent_loop():
    wb = Workbench()
    wb.ideas.create(**IDEA)
    resp = wb.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": "run_agent_loop",
                                 "arguments": {"idea_slug": IDEA["slug"]}}})
    assert "error" not in resp
    result = json.loads(resp["result"]["content"][0]["text"])
    assert result["final_state"]["status"] == "done"
    assert result["final_state"]["decision"] == "not_enough_data"
    assert result["events"][0] == {"type": "step-start", "node": "plan",
                                   "detail": {"attempt": 0}}


def test_agent_tools_list_includes_run_agent_loop():
    wb = Workbench()
    resp = wb.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = [t["name"] for t in resp["result"]["tools"]]
    assert names == ["list_ideas", "scaffold_prototype", "submit_feedback",
                     "prototype_metrics", "run_agent_loop"]
