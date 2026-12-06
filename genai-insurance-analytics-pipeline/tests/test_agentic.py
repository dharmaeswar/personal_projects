"""Tests for the agentic claims-servicing layer (genai_pipeline/agentic)."""

import pytest

from genai_pipeline import agentic


@pytest.fixture()
def warehouse(mart_rows):
    claims = {row["claim_id"]: dict(row) for row in mart_rows}
    policies = {f"P{i:04d}": {"policy_id": f"P{i:04d}",
                              "employer": f"Employer {i}",
                              "product": "STD",
                              "premium_monthly": 100.0 + i,
                              "lives_covered": 10 + i}
                for i in range(1, 61)}
    premiums = [{"policy_id": f"P{i:04d}", "amount": 100.0 + i}
                for i in range(1, 61) for _ in range(3)]
    return claims, policies, premiums


def test_retrieve_finds_elimination_period_doc():
    hits = agentic.retrieve(
        "What is the elimination period for short-term disability?")
    assert hits[0]["doc_id"] == "POL-STD-001"
    assert "elimination" in hits[0]["matched_terms"]


def test_tool_registry_denies_unscoped_call(warehouse):
    claims, policies, premiums = warehouse
    registry = agentic.build_registry(claims, policies, premiums)
    result = registry.call("claim_summary", scopes=("billing:read",),
                           claim_id="C0001")
    assert result["ok"] is False
    assert result["error"] == "scope denied"
    assert registry.audit_log[-1]["allowed"] is False


def test_tool_registry_unknown_tool_is_audited(warehouse):
    claims, policies, premiums = warehouse
    registry = agentic.build_registry(claims, policies, premiums)
    result = registry.call("pay_claim", scopes=("claims:read",),
                           claim_id="C0001")
    assert result["ok"] is False
    assert registry.audit_log[-1]["reason"] == "unknown tool"


def test_agent_answer_is_grounded_and_cited(warehouse):
    claims, policies, premiums = warehouse
    run = agentic.run_agent("What is the status of claim C0001?",
                            claims, policies, premiums)
    assert run["status"] == "complete"
    assert run["grounded"] is True
    assert run["unsupported_numbers"] == []
    assert run["citations"], "answer must cite a retrieved document"
    assert "C0001" in run["answer"]
    assert "7690.75" in run["answer"]
    steps = [s["step"] for s in run["trace"]]
    assert steps[:4] == ["plan", "retrieve", "tool_call", "compose"]


def test_high_value_claim_pauses_for_human_approval(warehouse):
    claims, policies, premiums = warehouse
    big = dict(claims["C0001"])
    big["amount"] = 25000.00
    claims["C0001"] = big
    run = agentic.run_agent("What is the status of claim C0001?",
                            claims, policies, premiums)
    assert run["status"] == "awaiting_approval"
    assert run["needs_approval"] is True
    resolved = agentic.resolve_approval(run, approved=True)
    assert resolved["status"] == "approved"


def test_rejected_approval_marks_run_rejected(warehouse):
    claims, policies, premiums = warehouse
    big = dict(claims["C0001"])
    big["amount"] = 25000.00
    claims["C0001"] = big
    run = agentic.run_agent("What is the status of claim C0001?",
                            claims, policies, premiums)
    resolved = agentic.resolve_approval(run, approved=False)
    assert resolved["status"] == "rejected"


def test_claim_filed_event_triggers_agent_run(warehouse):
    claims, policies, premiums = warehouse
    queue = agentic.EventQueue()
    queue.emit("claim_filed", {"claim_id": "C0002"})
    queue.drain(lambda event: agentic.handle_claim_filed(
        event, claims, policies, premiums))
    assert len(queue.handled) == 1
    assert queue.handled[0]["status"] in ("complete", "awaiting_approval")
    assert "C0002" in queue.handled[0]["answer"]


def test_evaluation_harness_reports_quality(warehouse):
    claims, policies, premiums = warehouse
    report = agentic.evaluate_agent(claims, policies, premiums)
    assert report["cases"] == 3
    assert report["groundedness_rate"] == 1.0
    assert report["citation_coverage"] == 1.0
    assert report["tool_success_rate"] == 1.0
    assert report["approval_routing_correct"] is True
