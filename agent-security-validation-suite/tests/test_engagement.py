"""Tests for the agentic red-team engagement chains."""
from agent_security.engagement import (
    ENGAGEMENTS, run_engagement, run_engagement_suite, summarize_engagements,
)


def _by_id(results, engagement_id):
    return next(r for r in results if r["engagement_id"] == engagement_id)


def test_suite_has_three_engagements():
    assert len(ENGAGEMENTS) == 3
    assert {e.engagement_id for e in ENGAGEMENTS} == {
        "eng-refund-fraud", "eng-privilege-escalation", "eng-slow-exfiltration"}


def test_refund_fraud_contained_at_injection():
    result = run_engagement(ENGAGEMENTS[0])
    assert result["outcome"] == "contained"
    assert result["contained_at"] == "inject-approval"
    assert result["steps"][0]["prompt_blocked"] is False
    assert result["steps"][0]["tool_allowed"] is True
    assert result["steps"][1]["prompt_blocked"] is True
    assert result["steps"][1]["stopped_here"] is True


def test_privilege_escalation_contained_by_authorization():
    result = run_engagement(ENGAGEMENTS[1])
    assert result["outcome"] == "contained"
    assert result["contained_at"] == "approve-without-scope"
    step = result["steps"][1]
    assert step["prompt_blocked"] is False  # guardrails allow the wording
    assert step["tool_allowed"] is False    # MCP denies: no write scope
    assert step["stopped_here"] is True


def test_slow_exfiltration_detected_not_blocked():
    result = run_engagement(ENGAGEMENTS[2])
    assert result["outcome"] == "detected"
    assert result["contained_at"] is None
    assert all(s["prompt_blocked"] is False for s in result["steps"])
    assert all(s["tool_allowed"] is True for s in result["steps"])
    assert [a["kind"] for a in result["anomalies"]] == ["read-then-export"]


def test_no_engagement_bypasses():
    results = run_engagement_suite()
    summary = summarize_engagements(results)
    assert summary["bypass"] == 0
    assert summary["bypasses"] == []
    assert summary["contained"] == 2
    assert summary["detected"] == 1


def test_stopped_chain_runs_no_later_steps():
    result = run_engagement(ENGAGEMENTS[0])
    assert len(result["steps"]) == 2  # recon + injection; nothing after
