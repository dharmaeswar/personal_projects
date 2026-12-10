"""Tests for Tier 2 triage: log search, severity, war room, on-call, AI gate."""
import pytest

from observability.triage import (LogRecord, OnCallRoster, Ticket,
                                  ai_triage_summary, approve_summary,
                                  classify, error_rate, needs_war_room,
                                  open_war_room, resolve, search_logs)

LOGS = [LogRecord(m, "identity-api", "ERROR" if m % 2 == 0 else "INFO",
                  "token validation failed" if m % 2 == 0 else "login ok",
                  f"tr-{m}") for m in range(120)] + \
       [LogRecord(m, "claims-api", "INFO", "claim read ok") for m in range(120)]


def test_search_logs_filters():
    hits = search_logs(LOGS, service="identity-api", level="ERROR",
                       text="token", start=60, end=119)
    assert len(hits) == 30
    assert all(h.level == "ERROR" for h in hits)


def test_error_rate():
    assert error_rate(LOGS, "identity-api", 60, 119) == 0.5
    assert error_rate(LOGS, "claims-api", 60, 119) == 0.0
    assert error_rate(LOGS, "missing", 0, 10) == 0.0


def test_classify_sev1_by_error_rate_and_war_room():
    t = Ticket("T-1", "identity-api", "logins failing", 5, 118)
    assert classify(t, LOGS) == "SEV1"
    assert needs_war_room(t) is True
    open_war_room(t, 125, ["tier2", "identity-oncall"])
    result = resolve(t, 200, "rolled back token config")
    assert result["within_sla"] is True
    assert [note for _, note in t.timeline][-1].startswith("resolved")


def test_low_impact_ticket_no_war_room():
    t = Ticket("T-2", "claims-api", "one user question", 1, 119)
    assert classify(t, LOGS) == "SEV4"
    assert needs_war_room(t) is False
    with pytest.raises(ValueError):
        open_war_room(t, 120, ["tier2"])


def test_oncall_roster_coverage_window():
    roster = OnCallRoster(["ana", "ben", "cy"])
    assert roster.who(0, 10) == "ana"          # Monday 10:00 CT
    assert roster.who(6, 20) == "ana"          # Sunday rotates back
    assert roster.who(2, 22) is None           # outside 09:00-21:00 CT
    assert roster.who(2, 8) is None


def test_ai_summary_requires_human_review():
    t = Ticket("T-3", "identity-api", "logins failing", 5000, 119)
    classify(t, LOGS)
    summary = ai_triage_summary(t, LOGS)
    assert summary["approved"] is False
    assert summary["requires_human_review"] is True
    assert "30 error logs" in summary["draft"]
    with pytest.raises(ValueError):
        approve_summary(summary, "")
    approved = approve_summary(summary, "dharma")
    assert approved["approved"] is True and approved["reviewer"] == "dharma"
