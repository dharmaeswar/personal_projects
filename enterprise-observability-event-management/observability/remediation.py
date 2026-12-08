"""Auto-remediation: high-confidence incidents trigger a playbook action.

A remediation fires only when confidence is high — a CRITICAL incident
whose correlated blast radius spans more than one service, or an
anomaly with |z| >= 5 — and only for services with a known playbook.
Every decision (fired or skipped, with the reason) is recorded, so the
run report shows exactly why automation acted or held back.
"""
from __future__ import annotations

from dataclasses import dataclass

from .aiops import Anomaly
from .processing import Incident

PLAYBOOKS: dict[str, str] = {
    "payments-api": "restart-service",
    "auth-service": "restart-service",
    "checkout-api": "scale-replicas",
    "search-api": "scale-replicas",
    "gateway": "failover-traffic",
    "inventory-db": "failover-traffic",
}


@dataclass
class RemediationAction:
    incident_id: str
    service: str
    action: str
    confidence: str
    reason: str


@dataclass
class RemediationDecision:
    fired: list[RemediationAction]
    skipped: list[dict]


def decide(incidents: list[Incident], anomalies: list[Anomaly]) -> RemediationDecision:
    """Decide auto-remediation for each incident."""
    fired: list[RemediationAction] = []
    skipped: list[dict] = []
    # max |z| per service, computed once per service.
    service_max_z: dict[str, float] = {}
    for a in anomalies:
        service_max_z[a.service] = max(service_max_z.get(a.service, 0.0), abs(a.z_score))

    for incident in incidents:
        playbook = PLAYBOOKS.get(incident.root_service)
        multi_service = len(incident.services) > 1
        z = service_max_z.get(incident.root_service, 0.0)
        high_confidence = (incident.severity == "CRITICAL" and multi_service) or z >= 5.0
        if playbook and high_confidence:
            fired.append(RemediationAction(
                incident_id=incident.incident_id,
                service=incident.root_service,
                action=playbook,
                confidence="high",
                reason=(f"{incident.severity} incident across {len(incident.services)} "
                        f"services; max |z| {z}"),
            ))
        else:
            reason = ("no playbook" if not playbook
                      else f"low confidence (severity {incident.severity}, "
                      f"{len(incident.services)} services, max |z| {z})")
            skipped.append({"incident_id": incident.incident_id,
                            "service": incident.root_service, "reason": reason})
    return RemediationDecision(fired=fired, skipped=skipped)
