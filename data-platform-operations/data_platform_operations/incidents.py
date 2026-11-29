"""Incident triage: severity, runbook matching, escalation.

Mirrors front-line incident work: an alert or support ticket comes in,
it is classified by severity from its signals, matched to the runbook
that covers that failure mode, and escalated to a senior engineer or
the owning team when it is out of scope for an Engineer I.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SEVERITIES = ("P1", "P2", "P3", "P4")

# Failure-mode keywords -> runbook file. Kept in code so the match is
# testable; the runbooks themselves live in runbooks/. Order matters:
# a failed run is matched to the failed-run runbook even when the title
# also names the extract, because the run failure is what must be fixed
# first.
RUNBOOKS = {
    "failed": "runbooks/failed-pipeline-run.md",
    "failure": "runbooks/failed-pipeline-run.md",
    "stale": "runbooks/stale-extract.md",
    "extract": "runbooks/stale-extract.md",
    "latency": "runbooks/data-latency-breach.md",
    "late": "runbooks/data-latency-breach.md",
    "slow": "runbooks/data-latency-breach.md",
}


@dataclass
class Incident:
    """One alert or support ticket, as triaged."""

    incident_id: str
    title: str
    source: str  # alert | ticket
    severity: str = "P4"
    affected_pipeline: str = ""
    runbook: str = ""
    escalated: bool = False
    notes: list[str] = field(default_factory=list)


def classify_severity(*, customers_affected: bool, data_stale: bool,
                      retry_succeeded: bool, business_hours: bool) -> str:
    """Severity from signals, not from gut feel.

    P1: customers or downstream teams are blocked right now.
    P2: data is stale past SLA during business hours.
    P3: a retry already fixed it, or the failure is off-hours.
    P4: everything else (cosmetic, single delayed non-critical run).
    """
    if customers_affected:
        return "P1"
    if data_stale and business_hours:
        return "P2"
    if retry_succeeded or not business_hours:
        return "P3"
    return "P4"


def match_runbook(title: str) -> str:
    """Return the runbook file for a failure mode, or '' when none fits.

    A title with no known failure keyword gets no runbook on purpose:
    inventing a procedure for an unknown failure is worse than saying
    none exists and escalating.
    """
    lowered = title.lower()
    for keyword, path in RUNBOOKS.items():
        if keyword in lowered:
            return path
    return ""


def needs_escalation(incident: Incident) -> bool:
    """Escalate P1/P2, or anything with no matching runbook."""
    return incident.severity in ("P1", "P2") or not incident.runbook


def triage(incident_id: str, title: str, source: str, *,
           affected_pipeline: str = "", **signals) -> Incident:
    """Classify, match a runbook, and decide escalation in one step."""
    severity = classify_severity(**signals)
    runbook = match_runbook(title)
    incident = Incident(
        incident_id=incident_id,
        title=title,
        source=source,
        severity=severity,
        affected_pipeline=affected_pipeline,
        runbook=runbook,
    )
    incident.escalated = needs_escalation(incident)
    if incident.escalated:
        incident.notes.append(
            "Escalated to senior engineer / owning team per runbook policy."
        )
    if not runbook:
        incident.notes.append(
            "No runbook matched this failure mode; do not improvise a fix."
        )
    return incident
