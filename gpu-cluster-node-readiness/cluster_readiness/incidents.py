"""Problem-report / incident lifecycle for front-line HPC operations.

Mirrors the Jump Trading HPC Operations Engineer duty to solve problem
reports from the research community, manage the entire problem lifecycle,
and escalate as needed. An incident is a plain data object: a report comes
in, it is triaged, diagnosed (often from a readiness check or a diagnosis
in this package), escalated when it needs another team or a vendor, and
resolved with a recorded root cause. Nothing here pages a real person or
touches a real ticketing system; the queue is in-memory and synthetic.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .checks import CheckResult, FAIL

SEVERITIES = ("critical", "high", "medium", "low")
STATUSES = ("open", "triaging", "diagnosing", "escalated", "resolved", "closed")

# The only allowed moves. An incident cannot jump from open to resolved
# without triage, and a closed incident never reopens through this queue —
# a new report opens a new incident instead.
LEGAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("triaging",),
    "triaging": ("diagnosing", "escalated"),
    "diagnosing": ("escalated", "resolved"),
    "escalated": ("diagnosing", "resolved"),
    "resolved": ("closed",),
    "closed": (),
}

# Acknowledge (move out of "open") within this many synthetic steps, or
# the incident counts as an SLA breach. Steps are demo clock ticks, not
# minutes: the queue models the rule, not a real pager.
ACK_SLA_STEPS = 3


@dataclass
class Incident:
    """One problem report, tracked from open to closed."""

    id: str
    title: str
    reporter: str
    severity: str = "medium"  # critical | high | medium | low
    status: str = "open"  # open | triaging | diagnosing | escalated | resolved | closed
    node: str = ""
    check_name: str = ""
    root_cause: str = ""
    history: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"unknown severity: {self.severity!r}")
        if self.status not in STATUSES:
            raise ValueError(f"unknown status: {self.status!r}")

    def transition(self, new_status: str, step: int, note: str = "") -> None:
        """Move the incident to a new status, recording the step.

        Raises ValueError on an illegal move so a caller cannot silently
        skip triage or reopen a closed incident.
        """
        if new_status not in LEGAL_TRANSITIONS[self.status]:
            raise ValueError(
                f"cannot move incident {self.id} from {self.status!r} "
                f"to {new_status!r}"
            )
        self.status = new_status
        entry = f"step {step}: -> {new_status}"
        if note:
            entry += f" ({note})"
        self.history.append(entry)

    def resolve(self, step: int, root_cause: str) -> None:
        """Resolve the incident, recording what actually caused it.

        A root cause is required: resolving without one hides the fix.
        """
        if not root_cause.strip():
            raise ValueError("a root cause is required to resolve an incident")
        self.root_cause = root_cause
        self.transition("resolved", step, note=f"root cause: {root_cause}")


def open_incident_from_check(
    check: CheckResult, reporter: str, severity: str, incident_id: str
) -> Incident:
    """Open an incident from a failing readiness check.

    The check name and detail become the incident title so the report
    carries exactly what the checker saw, with no paraphrase.
    """
    node = check.name.split(":", 1)[1] if ":" in check.name else ""
    return Incident(
        id=incident_id,
        title=f"{check.name}: {check.detail}",
        reporter=reporter,
        severity=severity,
        node=node,
        check_name=check.name,
    )


@dataclass
class IncidentQueue:
    """The front-line queue: every open report, newest last."""

    incidents: list[Incident] = field(default_factory=list)

    def add(self, incident: Incident) -> None:
        if any(i.id == incident.id for i in self.incidents):
            raise ValueError(f"duplicate incident id: {incident.id!r}")
        self.incidents.append(incident)

    @property
    def open_incidents(self) -> list[Incident]:
        """Incidents still needing work, in arrival order."""
        return [i for i in self.incidents if i.status not in ("resolved", "closed")]

    def by_severity(self, severity: str) -> list[Incident]:
        return [i for i in self.open_incidents if i.severity == severity]

    def oldest_unacknowledged(self) -> Incident | None:
        """The longest-waiting incident still in 'open' (never triaged)."""
        unacked = [i for i in self.incidents if i.status == "open"]
        return unacked[0] if unacked else None

    def ack_breaches(self, current_step: int) -> list[Incident]:
        """Open incidents whose acknowledge SLA has passed.

        The SLA is measured from the step recorded in the incident id
        suffix when present (e.g. "INC-12@step-4"), else from step 0.
        Kept simple on purpose: the queue models the rule, and the demo
        passes the step explicitly.
        """
        breaches = []
        for incident in self.incidents:
            if incident.status != "open":
                continue
            opened_at = 0
            if "@step-" in incident.id:
                try:
                    opened_at = int(incident.id.split("@step-", 1)[1])
                except ValueError:
                    opened_at = 0
            if current_step - opened_at > ACK_SLA_STEPS:
                breaches.append(incident)
        return breaches

    def failing_checks_to_incidents(
        self, results: list[CheckResult], reporter: str
    ) -> list[Incident]:
        """Open one incident per failing check, skipping ones already open.

        Severity is critical for a down node, high for other failures.
        """
        created = []
        for result in results:
            if result.verdict != FAIL:
                continue
            if any(
                i.check_name == result.name and i.status not in ("resolved", "closed")
                for i in self.incidents
            ):
                continue
            severity = (
                "critical"
                if "node is down" in result.detail
                else "high"
            )
            incident = open_incident_from_check(
                result, reporter, severity,
                incident_id=f"INC-{len(self.incidents) + 1:03d}",
            )
            self.add(incident)
            created.append(incident)
        return created
