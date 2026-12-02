"""Tests for the incident RCA module: rendering, validation, the
guardrail-to-fix mapping, and the rule that every failed guardrail
ends up with a lasting-fix action item.
"""

from __future__ import annotations

from deployment_guardrails.rca import (
    ActionItem,
    Incident,
    TimelineEvent,
    action_items_from_guardrails,
    complete_action_items,
    duration_minutes,
    render_rca,
    validate_incident,
)


def sample_incident(**overrides) -> Incident:
    fields = {
        "id": "INC-1042",
        "service": "checkout",
        "severity": "sev2",
        "title": "Checkout deploys blocked after canary stall",
        "detected_at": "2026-12-01T09:15:00",
        "resolved_at": "2026-12-01T10:05:00",
        "impact": "Checkout deploys were blocked for 50 minutes; no customer traffic was affected.",
        "root_cause": "The canary stage stalled at 5% because the new template omitted the readiness probe.",
        "timeline": [
            TimelineEvent("2026-12-01T09:15:00", "on-call", "Paged: canary stuck at 5% for 20 minutes."),
            TimelineEvent("2026-12-01T09:30:00", "on-call", "Found the template had no readiness probe."),
            TimelineEvent("2026-12-01T10:05:00", "on-call", "Rolled back to the previous version; canary cleared."),
        ],
        "contributing_factors": ["Template review did not check health checks."],
        "failed_guardrails": ["Missing readiness health check"],
        "action_items": [
            ActionItem(owner="platform-team", action="Roll back the bad template", due="2026-12-01"),
        ],
    }
    fields.update(overrides)
    return Incident(**fields)


def test_duration_minutes_counts_detection_to_resolution():
    assert duration_minutes(sample_incident()) == 50.0


def test_validate_accepts_a_complete_incident():
    assert validate_incident(sample_incident()) == []


def test_validate_flags_missing_root_cause():
    problems = validate_incident(sample_incident(root_cause="  "))
    assert "Root cause is missing" in problems


def test_validate_flags_unknown_severity():
    problems = validate_incident(sample_incident(severity="sev9"))
    assert any("Unknown severity" in p for p in problems)


def test_validate_flags_empty_timeline():
    problems = validate_incident(sample_incident(timeline=[]))
    assert "Timeline is empty" in problems


def test_validate_flags_timeline_out_of_order():
    incident = sample_incident()
    incident.timeline = list(reversed(incident.timeline))
    problems = validate_incident(incident)
    assert "Timeline is not in chronological order" in problems


def test_validate_flags_resolution_before_detection():
    problems = validate_incident(sample_incident(resolved_at="2026-12-01T09:00:00"))
    assert "Resolved time is not after detection time" in problems


def test_validate_flags_no_action_items_when_nothing_failed():
    problems = validate_incident(
        sample_incident(failed_guardrails=[], action_items=[])
    )
    assert "No action items assigned" in problems


def test_guardrail_fix_mapping_covers_each_known_failure():
    items = action_items_from_guardrails(
        [
            "Missing readiness health check",
            "CPU limit above the platform cap",
            "No rollback plan",
            "Canary jumped from 5% to 100%",
            "No backup on-call owner",
            "Deploy inside the change-freeze window",
        ]
    )
    assert len(items) == 6
    assert "health checks" in items[0].action
    assert "limits" in items[1].action
    assert "rollback" in items[2].action
    assert "canary" in items[3].action
    assert "on-call" in items[4].action
    assert "change-freeze" in items[5].action


def test_unknown_guardrail_gets_a_generic_follow_up():
    items = action_items_from_guardrails(["Mystery check failed"])
    assert len(items) == 1
    assert "Mystery check failed" in items[0].action


def test_complete_action_items_adds_missing_guardrail_fix():
    incident = sample_incident()
    items = complete_action_items(incident)
    # Explicit item + generated health-check fix for the failed guardrail.
    assert len(items) == 2
    assert any("health checks" in item.action for item in items)
    assert any("Roll back" in item.action for item in items)


def test_complete_action_items_skips_already_covered_guardrail():
    incident = sample_incident(
        action_items=[
            ActionItem(
                owner="platform-team",
                action="Require readiness + liveness health checks on every deployment template and block deploys without them",
            )
        ]
    )
    assert len(complete_action_items(incident)) == 1


def test_render_rca_contains_all_sections_in_order():
    text = render_rca(sample_incident())
    assert "# RCA INC-1042" in text
    assert "Checkout deploys blocked" in text
    assert "50 minutes" in text
    assert "canary stage stalled" in text
    sections = [
        "## Impact",
        "## Timeline",
        "## Root cause",
        "## Contributing factors",
        "## Failed guardrails",
        "## Action items",
    ]
    positions = [text.index(section) for section in sections]
    assert positions == sorted(positions)
    assert "09:15:00" in text and "10:05:00" in text
    assert "(owner: platform-team, due: 2026-12-01)" in text


def test_render_rca_notes_empty_factors_and_guardrails():
    text = render_rca(
        sample_incident(contributing_factors=[], failed_guardrails=[])
    )
    assert "None recorded." in text
    assert "no guardrail failed" in text
