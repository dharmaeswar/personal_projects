"""Incident response and blameless post-mortems (SRE / Ally JD).

Turns a correlated incident into a post-mortem record: timeline, duration
and time-to-restore, contributing factors, action items with owners, and
a recurrence check against earlier incidents with the same fingerprint.
All incidents are synthetic, planted by this project's own generator;
no real production incident is described.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TimelineEntry:
    minute: int
    actor: str
    note: str


@dataclass
class ActionItem:
    description: str
    owner: str
    due_in_days: int
    done: bool = False


@dataclass
class PostMortem:
    incident_id: str
    service: str
    severity: str
    title: str
    started_minute: int
    resolved_minute: int
    duration_minutes: int
    timeline: list[TimelineEntry]
    contributing_factors: list[str]
    action_items: list[ActionItem]
    recurrence_count: int
    recurrence_note: str

    def to_dict(self) -> dict:
        return {
            "incident_id": self.incident_id,
            "service": self.service,
            "severity": self.severity,
            "title": self.title,
            "started_minute": self.started_minute,
            "resolved_minute": self.resolved_minute,
            "duration_minutes": self.duration_minutes,
            "timeline": [{"minute": t.minute, "actor": t.actor, "note": t.note}
                         for t in self.timeline],
            "contributing_factors": list(self.contributing_factors),
            "action_items": [{"description": a.description, "owner": a.owner,
                              "due_in_days": a.due_in_days, "done": a.done}
                             for a in self.action_items],
            "recurrence_count": self.recurrence_count,
            "recurrence_note": self.recurrence_note,
        }


def build_postmortem(incident_id: str, service: str, severity: str, title: str,
                     started_minute: int, resolved_minute: int,
                     timeline: list[TimelineEntry],
                     contributing_factors: list[str],
                     action_items: list[ActionItem],
                     past_fingerprints: list[str] | None = None,
                     fingerprint: str = "") -> PostMortem:
    """Build a post-mortem; recurrence counts earlier incidents sharing the fingerprint."""
    if resolved_minute < started_minute:
        raise ValueError("resolved_minute cannot be before started_minute")
    if not timeline:
        raise ValueError("a post-mortem needs at least one timeline entry")
    history = past_fingerprints or []
    recurrences = history.count(fingerprint) if fingerprint else 0
    if recurrences == 0:
        note = "First occurrence of this failure pattern in the recorded history."
    elif recurrences == 1:
        note = "This failure pattern recurred once before; the earlier action items did not prevent it."
    else:
        note = (f"This failure pattern recurred {recurrences} times before; "
                "treat the fix as a reliability gap, not a one-off.")
    return PostMortem(
        incident_id=incident_id,
        service=service,
        severity=severity,
        title=title,
        started_minute=started_minute,
        resolved_minute=resolved_minute,
        duration_minutes=resolved_minute - started_minute,
        timeline=list(timeline),
        contributing_factors=list(contributing_factors),
        action_items=list(action_items),
        recurrence_count=recurrences,
        recurrence_note=note,
    )
