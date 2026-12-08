"""Tests for incident post-mortems (observability/postmortem.py)."""
import pytest

from observability.postmortem import ActionItem, TimelineEntry, build_postmortem


def _pm(**over):
    kw = dict(
        incident_id="INC-001",
        service="payments-api",
        severity="CRITICAL",
        title="Latency spike on payments-api",
        started_minute=120,
        resolved_minute=150,
        timeline=[TimelineEntry(120, "alerting", "Latency breach alert fired"),
                  TimelineEntry(125, "on-call", "Paged, acknowledged incident"),
                  TimelineEntry(150, "on-call", "Traffic shifted, latency recovered")],
        contributing_factors=["No circuit breaker on the payments path",
                              "Alert dedup gap let duplicates through"],
        action_items=[ActionItem("Add circuit breaker to payments path", "payments", 14),
                      ActionItem("Tighten dedup window for latency alerts", "platform", 7)],
    )
    kw.update(over)
    return build_postmortem(**kw)


def test_duration_and_fields():
    pm = _pm()
    assert pm.duration_minutes == 30
    assert pm.service == "payments-api"
    assert pm.to_dict()["duration_minutes"] == 30
    assert len(pm.action_items) == 2
    assert pm.action_items[0].owner == "payments"


def test_first_occurrence_note():
    pm = _pm(past_fingerprints=["other|metric|MAJOR"], fingerprint="payments-api|latency|CRITICAL")
    assert pm.recurrence_count == 0
    assert "First occurrence" in pm.recurrence_note


def test_recurrence_flagged():
    fp = "payments-api|latency|CRITICAL"
    pm = _pm(past_fingerprints=[fp, fp, "other|metric|MAJOR"], fingerprint=fp)
    assert pm.recurrence_count == 2
    assert "recurred 2 times" in pm.recurrence_note


def test_resolved_before_started_rejected():
    with pytest.raises(ValueError):
        _pm(started_minute=150, resolved_minute=120)


def test_empty_timeline_rejected():
    with pytest.raises(ValueError):
        _pm(timeline=[])
