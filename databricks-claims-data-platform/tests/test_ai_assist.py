"""Tests for the agentic-AI triage assistant (claims_platform.ai_assist)."""

from claims_platform.ai_assist import (
    SAFE_AUTO_ACTIONS,
    audit_entry,
    summarize_for_human,
    triage_run,
)


def _run(**overrides):
    base = {
        "logical_date": "2026-11-15",
        "failed_tasks": [],
        "quality_failures": [],
        "sla_breaches": [],
        "quarantined": 0,
        "ml_flagged": 0,
    }
    base.update(overrides)
    return base


def test_healthy_run_needs_nothing():
    triage = triage_run(_run())
    assert triage["status"] == "healthy"
    assert triage["findings"] == []
    assert triage["safe_auto_action"] is None
    assert triage["escalate"] is False
    assert triage["requires_human_approval"] is False


def test_failed_task_recommends_single_retry():
    triage = triage_run(_run(failed_tasks=["PublishGold"]))
    assert triage["status"] == "needs_attention"
    assert triage["safe_auto_action"] == "retry_task_once"
    assert triage["escalate"] is False
    assert triage["requires_human_approval"] is True
    assert "PublishGold" in triage["findings"][0]["evidence"]


def test_stale_extract_recommends_single_rerun():
    triage = triage_run(_run(quality_failures=["freshness_breach"]))
    assert triage["safe_auto_action"] == "rerun_extract_once"
    assert triage["escalate"] is False


def test_schema_drift_never_auto_remediated_and_escalates():
    triage = triage_run(_run(quality_failures=["schema_drift"]))
    assert triage["safe_auto_action"] is None
    assert triage["escalate"] is True
    assert "schema" in triage["findings"][0]["cause"].lower()


def test_unknown_signal_escalates_without_auto_action():
    triage = triage_run(_run(quality_failures=["mystery_check_xyz"]))
    assert triage["safe_auto_action"] is None
    assert triage["escalate"] is True
    assert triage["findings"][0]["cause"] == "Unrecognised failure signal."


def test_ml_flag_spike_goes_to_human_review_not_auto_decision():
    triage = triage_run(_run(ml_flagged=7))
    assert triage["status"] == "needs_attention"
    assert triage["safe_auto_action"] is None
    assert "human review" in triage["findings"][0]["fix"]
    # Below the spike threshold (5) no finding is raised.
    assert triage_run(_run(ml_flagged=4))["status"] == "healthy"


def test_only_safe_actions_ever_proposed():
    triage = triage_run(_run(
        failed_tasks=["PublishGold"],
        quality_failures=["freshness_breach", "schema_drift"],
        sla_breaches=["ScoreClaimsML"],
        ml_flagged=9,
    ))
    assert triage["safe_auto_action"] in SAFE_AUTO_ACTIONS
    assert triage["escalate"] is True  # schema drift has no safe action
    assert len(triage["findings"]) == 5


def test_audit_entry_records_decision_and_proposed_action():
    triage = triage_run(_run(failed_tasks=["PublishGold"]))
    entry = audit_entry(triage, decided_by="on-call", decision="approved_retry")
    assert entry["logical_date"] == "2026-11-15"
    assert entry["signals"] == ["task_failure"]
    assert entry["safe_auto_action_proposed"] == "retry_task_once"
    assert entry["decided_by"] == "on-call"
    assert entry["decision"] == "approved_retry"
    assert entry["requires_human_approval"] is True


def test_human_summary_states_action_and_escalation():
    healthy = summarize_for_human(triage_run(_run()))
    assert "healthy" in healthy and "Nothing to do" in healthy
    bad = summarize_for_human(triage_run(
        _run(quality_failures=["schema_drift"])))
    assert "needs attention" in bad
    assert "Escalate" in bad
