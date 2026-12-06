"""Tests for AI-assisted troubleshooting workflows (added Dec 6, 2026)."""

from datetime import datetime, timezone

import pytest

from support_automation.ai_workflows import (
    ESCALATE_AT,
    ErrorSignature,
    PromptLibrary,
    PromptTemplate,
    build_workflow_run,
    diagnose,
    escalation_score,
    should_escalate,
)
from support_automation.tickets import Priority, Ticket


def _ticket(priority=Priority.NORMAL):
    return Ticket(
        id=101,
        subject="Login fails with 500 after deploy",
        requester_email="user@example.com",
        product_area="billing",
        priority=priority,
    )


def _signatures():
    return [
        ErrorSignature(
            id="db-timeout",
            keywords=("timeout", "connection", "pool"),
            fix="Raise the pool size and check the DB replica lag.",
            kb_article="KB-1042",
            severity="high",
        ),
        ErrorSignature(
            id="auth-500",
            keywords=("500", "login", "token"),
            fix="Rotate the expired signing key and clear cached sessions.",
            kb_article="KB-1099",
            severity="critical",
        ),
    ]


def test_template_renders_variables():
    template = PromptTemplate(
        "triage", "billing",
        "Investigate ticket {ticket_id}: {subject}. Summarise the failure.",
    )
    assert template.render({"ticket_id": "101", "subject": "Login fails"}) == (
        "Investigate ticket 101: Login fails. Summarise the failure."
    )


def test_template_render_missing_variable_raises():
    template = PromptTemplate("triage", "billing", "Ticket {ticket_id}: {subject}")
    with pytest.raises(KeyError):
        template.render({"ticket_id": "101"})


def test_library_add_get_list():
    library = PromptLibrary()
    library.add(PromptTemplate("triage", "billing", "Triage {subject}"))
    library.add(PromptTemplate("triage", "crm", "Triage {subject}"))
    assert library.get("billing", "triage").product_area == "billing"
    assert [t.name for t in library.list_for_area("billing")] == ["triage"]
    with pytest.raises(KeyError):
        library.get("billing", "missing")
    with pytest.raises(ValueError):
        library.add(PromptTemplate("triage", "billing", "dup"))


def test_diagnose_ranks_best_match_first():
    log = "login failed: 500 on token refresh, then connection timeout"
    findings = diagnose(log, _signatures())
    assert [f.signature_id for f in findings] == ["auth-500", "db-timeout"]
    assert findings[0].matched_keywords == ("500", "login", "token")
    assert findings[0].confidence == pytest.approx(1.0)
    assert findings[1].confidence == pytest.approx(2 / 3)


def test_diagnose_no_match_returns_empty():
    assert diagnose("all green, no errors today", _signatures()) == []


def test_diagnose_match_is_case_insensitive_whole_word():
    log = "TIMEOUT in the pool; the timeouts keep coming"
    findings = diagnose(log, _signatures())
    assert len(findings) == 1
    assert findings[0].signature_id == "db-timeout"
    # "timeouts" does not match whole-word "timeout"; only one hit.
    assert findings[0].matched_keywords == ("timeout", "pool")


def test_escalation_score_weights():
    urgent = _ticket(Priority.URGENT)
    assert escalation_score(urgent, False, 0) == 40
    assert escalation_score(urgent, True, 0) == 70
    assert escalation_score(_ticket(Priority.NORMAL), False, 0) == 10
    assert escalation_score(_ticket(Priority.NORMAL), True, 3) == 55
    # Repeat count caps at 3 (+15 max).
    assert escalation_score(_ticket(Priority.LOW), False, 10) == 15
    with pytest.raises(ValueError):
        escalation_score(_ticket(), False, -1)


def test_should_escalate_threshold():
    assert should_escalate(_ticket(Priority.URGENT), True, 0)
    assert not should_escalate(_ticket(Priority.NORMAL), False, 0)
    assert escalation_score(_ticket(Priority.HIGH), True, 1) == 60
    assert should_escalate(_ticket(Priority.HIGH), True, 1)
    assert ESCALATE_AT == 50


def test_build_workflow_run_records_everything():
    library = PromptLibrary()
    library.add(PromptTemplate(
        "triage", "billing",
        "Ticket {ticket_id}: {subject} — find the root cause.",
    ))
    run = build_workflow_run(
        _ticket(), library, "triage",
        "login 500, token expired", _signatures(),
    )
    assert run["ticket_id"] == 101
    assert run["template"] == "triage v1"
    assert "Ticket 101: Login fails with 500 after deploy" in run["prompt"]
    assert run["findings"][0]["signature"] == "auth-500"
    assert run["findings"][0]["kb_article"] == "KB-1099"
    assert run["escalation_score"] == 10
    assert run["escalate"] is False


def test_build_workflow_run_escalates_urgent():
    library = PromptLibrary()
    library.add(PromptTemplate("triage", "billing", "Ticket {ticket_id}"))
    run = build_workflow_run(
        _ticket(Priority.URGENT), library, "triage", "ok", _signatures(),
    )
    assert run["escalate"] is False  # 40 < 50 without breach/repeats
    assert run["escalation_score"] == 40
