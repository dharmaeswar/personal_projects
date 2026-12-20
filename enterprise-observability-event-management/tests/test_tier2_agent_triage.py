"""Tests for Tier 2 AI-agent automated incident triage (synthetic)."""
import pytest

from observability.tier2_agent_triage import (
    Signal, agent_triage, classify_severity, match_runbook,
    normalize_signals, triage_metrics,
)


def sig(minute, service, message, level="ERROR", source="logs", users=0):
    return Signal(minute=minute, source=source, service=service,
                  level=level, message=message, users_affected=users)


def test_normalize_dedupes_refires_across_sources():
    signals = [sig(m, "identity-login", "token validation failed",
                   source=s)
               for m, s in [(0, "logs"), (1, "logs"), (2, "traces")]]
    out = normalize_signals(signals)
    assert len(out) == 1
    assert out[0]["count"] == 3
    assert out[0]["sources"] == ["logs", "traces"]


def test_runbook_match_and_unknown_signature():
    rb = match_runbook("MFA provider timeout after 5000ms")
    assert rb["runbook_id"] == "RB-ID-02" and rb["state_changing"] is True
    assert match_runbook("something entirely new") is None


def test_severity_thresholds():
    assert classify_severity(1500, 1, "member-portal") == "SEV1"
    assert classify_severity(0, 30, "member-portal") == "SEV2"
    assert classify_severity(20, 0, "member-portal") == "SEV3"
    assert classify_severity(0, 1, "member-portal") == "SEV4"


def test_agent_plan_routes_identity_and_opens_war_room():
    signals = [sig(m, "identity-login", "mfa provider timeout", users=500)
               for m in range(30)]
    plans = agent_triage(signals, weekday=2, hour_ct=14)
    assert len(plans) == 1
    plan = plans[0]
    assert plan.queue == "identity-support" and plan.severity == "SEV2"
    assert plan.needs_war_room is True
    steps = {s for s, _, _ in plan.steps}
    assert {"correlate", "classify", "route", "runbook",
            "war_room", "on_call", "draft_note"} <= steps


def test_gated_steps_blocked_until_named_human_approves():
    signals = [sig(m, "identity-login", "mfa provider timeout", users=500)
               for m in range(30)]
    plan = agent_triage(signals, weekday=0, hour_ct=10)[0]
    executed = dict(plan.execute())
    assert executed["runbook"].startswith("blocked")
    assert executed["correlate"] == "done"
    with pytest.raises(ValueError):
        plan.approve("")
    plan.approve("tier2-lead")
    plan.executed = []
    assert dict(plan.execute())["runbook"] == "done"


def test_outside_oncall_window_queues_instead_of_paging():
    signals = [sig(0, "member-portal", "upstream 503", users=5)]
    plan = agent_triage(signals, weekday=6, hour_ct=23)[0]
    on_call = [d for s, d, _ in plan.steps if s == "on_call"][0]
    assert "outside" in on_call and "next covered window" in on_call


def test_unknown_service_routes_general_and_escalates_runbook():
    signals = [sig(0, "new-service", "novel failure mode", users=1)]
    plan = agent_triage(signals, weekday=1, hour_ct=9)[0]
    assert plan.queue == "general-support"
    runbook = [d for s, d, _ in plan.steps if s == "runbook"][0]
    assert "escalate to Tier 3" in runbook


def test_metrics_summarize_plans():
    signals = ([sig(m, "identity-login", "mfa provider timeout",
                    users=2000) for m in range(5)]
               + [sig(0, "member-portal", "upstream 503", users=2)])
    plans = agent_triage(signals, weekday=3, hour_ct=12)
    metrics = triage_metrics(plans, raw_signal_count=len(signals))
    assert metrics["incidents"] == 2
    assert metrics["by_severity"]["SEV1"] == 1
    assert metrics["war_rooms"] >= 1 and metrics["gated_steps"] >= 1
