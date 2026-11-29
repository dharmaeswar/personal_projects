"""Demo: an urgent billing ticket, end to end.

Intake -> routing -> SLA check -> integrations -> solve -> audit.
All data is synthetic.
"""
from datetime import datetime, timezone

from support_automation.forms import incident_form, submit_form
from support_automation.governance import AuditLog, check_workflow_standards
from support_automation.integrations import IntegrationHub
from support_automation.lifecycle import provisioning_checklist
from support_automation.routing import Agent, apply_routing, default_rules, route
from support_automation.sla import evaluate_sla
from support_automation.tickets import Priority, Status, TicketStore


def main() -> None:
    store = TicketStore()
    hub = IntegrationHub()
    audit = AuditLog()

    # 1. Intake through the incident form.
    ticket, _ = submit_form(
        incident_form(),
        {"subject": "Zendesk sync is down", "impact": "all support agents",
         "priority": "urgent", "started_at": "2026-11-29 09:00"},
        store, "oncall@example.com")
    audit.record("oncall", "ticket.created", {"ticket_id": ticket.id})
    hub.ticket_created(ticket.id, ticket.subject, "urgent", ticket.product_area)
    print(f"Ticket {ticket.id} created: {ticket.subject} [{ticket.priority.value}]")

    # 2. Route to the least-loaded eligible agent.
    agents = [Agent("amy", {"platform"}), Agent("ben", {"platform"})]
    counts = {"amy": 4, "ben": 1}
    decision = route(ticket, default_rules(), agents, counts)
    apply_routing(ticket, decision)
    ticket.transition(Status.OPEN, decision.assignee or "system")
    audit.record(decision.assignee or "system", "ticket.routed",
                 {"ticket_id": ticket.id, "group": decision.group})
    print(f"Routed to {decision.group} / {decision.assignee} via {decision.rule}")

    # 3. SLA: urgent = 30 min first response, 4 h resolution (business minutes).
    state = evaluate_sla(ticket.priority, ticket.created_at,
                         datetime.now(timezone.utc))
    print(f"SLA: first response due in {state.first_response_due_in_min} business "
          f"min; resolution due in {state.resolution_due_in_min} business min")

    # 4. Provisioning checklist for the new agent who will help.
    run = provisioning_checklist("new-agent@example.com")
    run.complete("approval", "manager")
    run.complete("account", "admin")
    print(f"Provisioning: {run.progress()[0]}/{run.progress()[1]} steps done; "
          f"next: {[s.key for s in run.next_steps()]}")

    # 5. Solve, sync everywhere, audit.
    ticket.transition(Status.SOLVED, "ben")
    hub.ticket_solved(ticket.id, "Restarted the sync worker. Verified tickets "
                                 "flow again. No data was lost.")
    audit.record("ben", "ticket.solved", {"ticket_id": ticket.id})
    print(f"Ticket {ticket.id} solved; audit chain valid: {audit.verify_chain()}")
    print(f"Outbox events: {len(hub.outbox.entries)} "
          f"({', '.join(sorted({e.system for e in hub.outbox.entries}))})")
    print("Workflow standards problems:",
          check_workflow_standards({"owner": "platform-support",
                                    "sla_policy": "standard",
                                    "audit_logging": True,
                                    "steps": ["intake", "route", "solve"]}))


if __name__ == "__main__":
    main()
