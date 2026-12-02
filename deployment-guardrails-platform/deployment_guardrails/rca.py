"""Incident RCA (root cause analysis) documents.

When an incident closes, the responder writes an RCA that leads to
a lasting fix instead of a one-line "fixed it". An RCA records what
broke, the timeline of what happened, the root cause, and one action
item per cause -- and every guardrail that failed during the
incident gets a matching action item, so the same failure cannot
come back through the same hole.

Timestamps are ISO strings ("2026-12-01T09:15:00"); they compare
lexicographically, so a timeline must be written in order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from deployment_guardrails.oncall import SEVERITY_ORDER

# Failed-guardrail keyword -> lasting fix the RCA should carry.
# A guardrail that failed without a fix is an incident waiting to
# repeat, so render_rca() adds one of these for every failed
# guardrail that has no explicit action item of its own.
GUARDRAIL_FIXES: dict[str, str] = {
    "health check": (
        "Require readiness + liveness health checks on every "
        "deployment template and block deploys without them"
    ),
    "limit": (
        "Enforce CPU/memory limits in the template schema so a "
        "deploy without declared limits cannot be submitted"
    ),
    "rollback": (
        "Require a named previous version, rollback steps, and "
        "automated rollback on every deployment template"
    ),
    "canary": (
        "Add automated canary analysis that halts the rollout "
        "when the error rate rises above the canary threshold"
    ),
    "on-call": (
        "Require distinct primary and backup on-call owners on "
        "every deployment template before it can be approved"
    ),
    "change-freeze": (
        "Enforce the change-freeze window in the deploy pipeline "
        "itself, not only in review"
    ),
}


@dataclass
class TimelineEvent:
    """One step in the incident timeline."""

    time: str  # ISO timestamp, e.g. "2026-12-01T09:15:00"
    actor: str
    note: str


@dataclass
class ActionItem:
    """One lasting fix, with a named owner and a due date."""

    owner: str
    action: str
    due: str = "next sprint"


@dataclass
class Incident:
    """Everything an RCA needs: what broke, when, why, and the fix."""

    id: str
    service: str
    severity: str
    title: str
    detected_at: str
    resolved_at: str
    impact: str
    root_cause: str
    timeline: list[TimelineEvent] = field(default_factory=list)
    contributing_factors: list[str] = field(default_factory=list)
    failed_guardrails: list[str] = field(default_factory=list)
    action_items: list[ActionItem] = field(default_factory=list)


def duration_minutes(incident: Incident) -> float:
    """Minutes from detection to resolution."""
    start = datetime.fromisoformat(incident.detected_at)
    end = datetime.fromisoformat(incident.resolved_at)
    return (end - start).total_seconds() / 60


def action_items_from_guardrails(
    failed_guardrails: list[str], owner: str = "platform-team"
) -> list[ActionItem]:
    """One lasting-fix action item per failed guardrail.

    A guardrail whose wording matches a known failure gets the
    specific fix; an unknown one gets a generic follow-up so it is
    still tracked instead of dropped.
    """
    items: list[ActionItem] = []
    for guardrail in failed_guardrails:
        text = guardrail.lower()
        fix = next(
            (fix for keyword, fix in GUARDRAIL_FIXES.items()
             if keyword in text),
            None,
        )
        if fix is None:
            fix = (
                "Investigate the failed guardrail and add a lasting "
                f"fix for it: {guardrail}"
            )
        items.append(ActionItem(owner=owner, action=fix))
    return items


def validate_incident(incident: Incident) -> list[str]:
    """Problems with an RCA draft, in plain words.

    An RCA is not ready to share when the timeline is out of order,
    the resolution predates detection, the root cause is missing,
    the severity is unknown, or nothing is assigned to fix it.
    """
    problems: list[str] = []
    if incident.severity.lower() not in SEVERITY_ORDER:
        problems.append(f"Unknown severity: {incident.severity}")
    if not incident.root_cause.strip():
        problems.append("Root cause is missing")
    if not incident.timeline:
        problems.append("Timeline is empty")
    times = [event.time for event in incident.timeline]
    if times != sorted(times):
        problems.append("Timeline is not in chronological order")
    if incident.resolved_at <= incident.detected_at:
        problems.append("Resolved time is not after detection time")
    if not incident.action_items and not incident.failed_guardrails:
        problems.append("No action items assigned")
    return problems


def complete_action_items(incident: Incident) -> list[ActionItem]:
    """Explicit action items plus a generated fix for every failed
    guardrail that has no explicit item covering it."""
    items = list(incident.action_items)
    covered = " ".join(item.action.lower() for item in items)
    for guardrail in incident.failed_guardrails:
        text = guardrail.lower()
        fix = next(
            (fix for keyword, fix in GUARDRAIL_FIXES.items()
             if keyword in text),
            None,
        )
        if fix is None:
            fix = (
                "Investigate the failed guardrail and add a lasting "
                f"fix for it: {guardrail}"
            )
        # A guardrail is covered when an explicit item already
        # carries its fix (or names the guardrail itself).
        if fix.lower() in covered or text in covered:
            continue
        items.append(ActionItem(owner="platform-team", action=fix))
    return items


def render_rca(incident: Incident) -> str:
    """Render the incident as a Markdown RCA document."""
    lines = [
        f"# RCA {incident.id}: {incident.title}",
        "",
        f"- **Service:** {incident.service}",
        f"- **Severity:** {incident.severity}",
        f"- **Detected:** {incident.detected_at}",
        f"- **Resolved:** {incident.resolved_at}",
        f"- **Duration:** {duration_minutes(incident):.0f} minutes",
        "",
        "## Impact",
        "",
        incident.impact,
        "",
        "## Timeline",
        "",
    ]
    for event in incident.timeline:
        lines.append(f"- {event.time} — {event.actor}: {event.note}")
    lines += ["", "## Root cause", "", incident.root_cause, ""]
    lines += ["## Contributing factors", ""]
    if incident.contributing_factors:
        for factor in incident.contributing_factors:
            lines.append(f"- {factor}")
    else:
        lines.append("None recorded.")
    lines += ["", "## Failed guardrails", ""]
    if incident.failed_guardrails:
        for guardrail in incident.failed_guardrails:
            lines.append(f"- {guardrail}")
    else:
        lines.append("None — no guardrail failed during this incident.")
    lines += ["", "## Action items", ""]
    for item in complete_action_items(incident):
        lines.append(
            f"- [ ] {item.action} (owner: {item.owner}, due: {item.due})"
        )
    lines.append("")
    return "\n".join(lines)
