"""Monitoring & incident management: structured logs, alerts, escalation.

Standardized logging (one JSON line per event), alerting on thresholds, and
escalation when an incident is not acknowledged in time.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from .models import Incident

logger = logging.getLogger("selfservice.monitoring")

ESCALATION_MINUTES = {"critical": 15, "high": 60, "medium": 240, "low": 1440}


def log_event(event: str, dataset_id: str | None = None, **fields: object) -> str:
    """Emit one structured JSON log line; returns the line (also logged)."""
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "dataset_id": dataset_id,
        **{k: str(v) for k, v in fields.items()},
    }
    line = json.dumps(record, sort_keys=True)
    logger.info(line)
    return line


class IncidentStore:
    """In-memory incident store (the real product persists to a table)."""

    def __init__(self) -> None:
        self._incidents: dict[str, Incident] = {}
        self._opened_at: dict[str, datetime] = {}
        self._counter = 0

    def open(self, title: str, severity: str, dataset_id: str | None = None) -> Incident:
        self._counter += 1
        incident = Incident(
            incident_id=f"INC-{self._counter:04d}",
            severity=severity,
            title=title,
            dataset_id=dataset_id,
        )
        self._incidents[incident.incident_id] = incident
        self._opened_at[incident.incident_id] = datetime.now(timezone.utc)
        log_event("incident.opened", dataset_id, incident_id=incident.incident_id,
                  severity=severity, title=title)
        return incident

    def acknowledge(self, incident_id: str) -> Incident:
        incident = self._incidents[incident_id]
        incident.status = "acknowledged"
        log_event("incident.acknowledged", incident.dataset_id, incident_id=incident_id)
        return incident

    def resolve(self, incident_id: str) -> Incident:
        incident = self._incidents[incident_id]
        incident.status = "resolved"
        log_event("incident.resolved", incident.dataset_id, incident_id=incident_id)
        return incident

    def escalate_overdue(self, now: datetime | None = None) -> list[Incident]:
        """Escalate open incidents past their acknowledgement window."""
        now = now or datetime.now(timezone.utc)
        escalated = []
        for incident in self._incidents.values():
            if incident.status != "open":
                continue
            opened = self._opened_at[incident.incident_id]
            window = ESCALATION_MINUTES.get(incident.severity, 1440)
            if (now - opened).total_seconds() / 60 >= window:
                incident.status = "escalated"
                escalated.append(incident)
                log_event("incident.escalated", incident.dataset_id,
                          incident_id=incident.incident_id, severity=incident.severity)
        return escalated

    def list_open(self) -> list[Incident]:
        return [i for i in self._incidents.values() if i.status in {"open", "escalated"}]
