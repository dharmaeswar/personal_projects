"""Tier 2 operational support: incident triage, log search, war rooms.

Added Dec 10, 2026 for a Tier 2 operational / support / implementation
specialist style role: customer incident tickets on identity and health
platforms, system-health monitoring, war rooms, scheduled on-call, and
AI-assisted automation with human review.

Honest scope: this models the *workflow* in plain Python over synthetic
structured logs. It is not Datadog, Kibana, or Splunk, calls no vendor
API, and makes no claim of production experience with those tools.
The log search here is generic field/text filtering of the kind any
log platform exposes; the on-call roster models a 09:00-21:00 CT
seven-day coverage window; the AI triage summary is a deterministic
extractive stand-in whose output cannot be sent until a human approves
it (responsible-AI review gate).
"""
from dataclasses import dataclass, field

SEVERITIES = ("SEV1", "SEV2", "SEV3", "SEV4")
# Minutes to first response / resolution target per severity.
SLA_MINUTES = {"SEV1": (15, 240), "SEV2": (30, 480),
               "SEV3": (240, 1440), "SEV4": (1440, 4320)}


@dataclass(frozen=True)
class LogRecord:
    minute: int          # minutes since window start
    service: str
    level: str           # INFO / WARN / ERROR
    message: str
    trace_id: str = ""


def search_logs(logs, service=None, level=None, text=None,
                start=None, end=None):
    """Generic structured-log search: field filters + substring + window."""
    out = []
    for rec in logs:
        if service and rec.service != service:
            continue
        if level and rec.level != level:
            continue
        if text and text.lower() not in rec.message.lower():
            continue
        if start is not None and rec.minute < start:
            continue
        if end is not None and rec.minute > end:
            continue
        out.append(rec)
    return out


def error_rate(logs, service, start, end):
    """Share of ERROR records for one service inside a window (0..1)."""
    window = search_logs(logs, service=service, start=start, end=end)
    if not window:
        return 0.0
    errors = [r for r in window if r.level == "ERROR"]
    return len(errors) / len(window)


@dataclass
class Ticket:
    ticket_id: str
    service: str
    summary: str
    users_affected: int
    opened_minute: int
    severity: str = ""
    status: str = "open"          # open -> triaged -> war_room -> resolved
    timeline: list = field(default_factory=list)

    def log(self, minute, note):
        self.timeline.append((minute, note))


def classify(ticket, logs):
    """Severity from blast radius + live error rate in the last hour."""
    rate = error_rate(logs, ticket.service,
                      max(0, ticket.opened_minute - 60),
                      ticket.opened_minute)
    if ticket.users_affected >= 1000 or rate >= 0.5:
        sev = "SEV1"
    elif ticket.users_affected >= 100 or rate >= 0.2:
        sev = "SEV2"
    elif ticket.users_affected >= 10 or rate >= 0.05:
        sev = "SEV3"
    else:
        sev = "SEV4"
    ticket.severity = sev
    ticket.status = "triaged"
    ticket.log(ticket.opened_minute,
               f"classified {sev} (users={ticket.users_affected}, "
               f"error_rate={rate:.2f})")
    return sev


def needs_war_room(ticket):
    """War room for SEV1/SEV2, or SEV3 touching an identity service."""
    if ticket.severity in ("SEV1", "SEV2"):
        return True
    return ticket.severity == "SEV3" and "identity" in ticket.service


def open_war_room(ticket, minute, participants):
    if not needs_war_room(ticket):
        raise ValueError(f"{ticket.severity} ticket does not open a war room")
    ticket.status = "war_room"
    ticket.log(minute, "war room opened: " + ", ".join(participants))
    return ticket


def resolve(ticket, minute, resolution):
    ticket.status = "resolved"
    ticket.log(minute, f"resolved: {resolution}")
    respond, resolve_by = SLA_MINUTES[ticket.severity]
    return {"duration_minutes": minute - ticket.opened_minute,
            "resolution_sla_minutes": resolve_by,
            "within_sla": minute - ticket.opened_minute <= resolve_by}


class OnCallRoster:
    """Seven-day 09:00-21:00 CT coverage, one primary per day."""

    def __init__(self, engineers):
        if not engineers:
            raise ValueError("roster needs at least one engineer")
        self.engineers = list(engineers)

    def primary(self, weekday):        # Monday=0 .. Sunday=6
        return self.engineers[weekday % len(self.engineers)]

    def is_covered(self, weekday, hour_ct):
        return 9 <= hour_ct < 21

    def who(self, weekday, hour_ct):
        return self.primary(weekday) if self.is_covered(weekday, hour_ct) else None


def ai_triage_summary(ticket, logs):
    """Deterministic extractive summary; human approval required to send.

    Models an enterprise AI agent drafting the triage note: it only
    restates ticket fields and matching error logs, and the result is
    explicitly marked unapproved until a human reviews it.
    """
    errors = search_logs(logs, service=ticket.service, level="ERROR",
                         start=max(0, ticket.opened_minute - 60),
                         end=ticket.opened_minute)
    top = errors[0].message if errors else "no matching error logs"
    return {
        "draft": (f"{ticket.severity} on {ticket.service}: {ticket.summary}. "
                  f"{len(errors)} error logs in the last hour; "
                  f"first: {top}."),
        "approved": False,
        "requires_human_review": True,
    }


def approve_summary(summary, reviewer):
    if not reviewer:
        raise ValueError("a named human reviewer must approve AI output")
    summary = dict(summary)
    summary["approved"] = True
    summary["reviewer"] = reviewer
    return summary
