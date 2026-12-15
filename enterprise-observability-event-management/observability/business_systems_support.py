"""Synthetic enterprise business-systems support workflow.

Models Associate Business Systems Analyst work: requirements to technical
specs, L2/L3 incident/problem/change handling, UAT/release readiness,
configuration/access/report controls, and automation opportunities.
No real UHG/Optum system, healthcare data, or vendor tool is claimed.
"""
from dataclasses import dataclass, field

@dataclass
class Ticket:
    ticket_id: str
    kind: str  # incident, service_request, problem, change
    severity: int
    status: str = "open"
    root_cause: str = ""
    sla_hours: float = 24.0
    age_hours: float = 0.0

    @property
    def sla_breached(self):
        return self.age_hours > self.sla_hours and self.status != "closed"

def translate_requirement(requirement):
    text = requirement.lower()
    if "report" in text: area = "reporting"
    elif "access" in text or "role" in text: area = "access_control"
    elif "workflow" in text or "approval" in text: area = "workflow"
    elif "integration" in text or "vendor" in text: area = "integration"
    else: area = "configuration"
    return {"requirement": requirement, "system_area": area,
            "spec": f"Configure {area} to satisfy: {requirement}",
            "acceptance": ["UAT case passes", "audit record written", "rollback documented"]}

def triage(tickets):
    rank = {"incident": 0, "problem": 1, "change": 2, "service_request": 3}
    return sorted([t for t in tickets if t.status != "closed"],
                  key=lambda t: (not t.sla_breached, t.severity, rank.get(t.kind, 9), t.ticket_id))

def release_readiness(checks):
    required = ["uat_passed", "defects_resolved", "config_reviewed", "access_reviewed",
                "rollback_ready", "stakeholder_notified"]
    blockers = [name for name in required if not checks.get(name)]
    return {"ready": not blockers, "blockers": blockers}

def access_change(user, role, requested_by, approved_by):
    if requested_by == approved_by:
        return {"approved": False, "reason": "segregation of duties: requester cannot approve"}
    if role not in {"viewer", "analyst", "admin"}:
        return {"approved": False, "reason": f"unknown role: {role}"}
    return {"approved": True, "user": user, "role": role, "audit": f"{approved_by} approved {role} for {user}"}

def automation_opportunities(tickets):
    recurring = {}
    for ticket in tickets:
        if ticket.root_cause:
            recurring[ticket.root_cause] = recurring.get(ticket.root_cause, 0) + 1
    return [{"root_cause": cause, "count": count, "action": "automate or fix permanently"}
            for cause, count in sorted(recurring.items()) if count >= 3]

def support_report(tickets):
    open_tickets = [t for t in tickets if t.status != "closed"]
    return {"open": len(open_tickets),
            "sla_breached": sum(t.sla_breached for t in open_tickets),
            "by_kind": {k: sum(t.kind == k for t in open_tickets)
                        for k in sorted({t.kind for t in open_tickets})},
            "next_up": [t.ticket_id for t in triage(tickets)[:3]]}
