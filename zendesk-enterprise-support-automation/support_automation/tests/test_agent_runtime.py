"""Tests for the ITSM agent runtime (orchestration/grounding/eval)."""

import pytest

from support_automation.agent_runtime import (
    EvalCase,
    ITSMAgent,
    KnowledgeBase,
    classify,
    evaluate,
    seed_kb,
)


@pytest.fixture()
def agent():
    return ITSMAgent(seed_kb())


def test_classify_password():
    assert classify("I am locked out, reset my password") == "password_reset"


def test_classify_access():
    assert classify("grant me VPN access permission") == "access_request"


def test_classify_device():
    assert classify("my laptop is slow and wifi drops") == "device_issue"


def test_classify_fallback_how_to():
    assert classify("where is the holiday calendar") == "how_to"


def test_retrieval_returns_citations(agent):
    run = agent.run("reset my locked password")
    assert run.grounded
    assert run.citations[0].article_id == "KB-001"
    assert "[source: KB-001]" in run.answer or run.escalated


def test_ungrounded_request_escalates_without_acting(agent):
    run = agent.run("book a flight to the moon base")
    assert not run.grounded
    assert run.escalated
    assert not run.executed
    assert agent.executed_actions == []


def test_state_changing_tool_needs_approval(agent):
    run = agent.run("reset my locked password")
    assert run.needs_approval
    assert run.approved is False
    assert run.escalated
    assert not run.executed


def test_approved_state_changing_tool_executes(agent):
    run = agent.run("reset my locked password", approver=lambda r, t: True)
    assert run.executed
    assert not run.escalated
    assert agent.executed_actions[0][0] == "reset_password"


def test_denied_approval_escalates(agent):
    run = agent.run("grant VPN access permission", approver=lambda r, t: False)
    assert run.escalated
    assert not run.executed


def test_read_only_tool_runs_without_approval(agent):
    run = agent.run("laptop slow wifi crash battery")
    assert run.intent == "device_issue"
    assert not run.needs_approval
    assert run.executed


def test_trail_records_every_step(agent):
    run = agent.run("reset my locked password", approver=lambda r, t: True)
    assert run.trail[0].startswith("classify:")
    assert any(s.startswith("retrieve:") for s in run.trail)
    assert run.trail[-1].startswith("execute:")


def test_empty_kb_rejected():
    with pytest.raises(ValueError):
        KnowledgeBase([])


def test_evaluate_scores_all_dimensions(agent):
    cases = [
        EvalCase("reset my locked password", "password_reset", True, False,
                 approve=True),
        EvalCase("grant VPN access permission", "access_request", True, True),
        EvalCase("laptop slow wifi crash", "device_issue", True, False),
        EvalCase("book a flight to the moon", "how_to", False, True),
    ]
    report = evaluate(agent, cases)
    assert report.total == 4
    assert report.intent_accuracy == 1.0
    assert report.grounding_accuracy == 1.0
    assert report.escalation_accuracy == 1.0
    assert report.failures == ()


def test_evaluate_reports_failures(agent):
    cases = [EvalCase("reset my locked password", "device_issue", True, False,
                      approve=True)]
    report = evaluate(agent, cases)
    assert report.intent_accuracy == 0.0
    assert report.failures == ("reset my locked password",)


def test_evaluate_empty_rejected(agent):
    with pytest.raises(ValueError):
        evaluate(agent, [])
