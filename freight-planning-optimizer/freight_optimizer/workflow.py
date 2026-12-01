"""Event log and workflow orchestration for freight plans.

Events are the audit trail: every plan change appends an event, and
subscribers (for example, a notifier or a metrics counter) are called on
each event — the event-driven integration pattern the planning platform
needs. The workflow is a small state machine with explicit gates:
a plan cannot be approved while shipments are unassigned, and it cannot
execute before approval.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Plan

VALID_TRANSITIONS = {
    "DRAFT": {"VALIDATED"},
    "VALIDATED": {"APPROVED", "DRAFT"},
    "APPROVED": {"EXECUTED"},
    "EXECUTED": set(),
}


@dataclass
class PlanEvent:
    plan_id: str
    event_type: str
    detail: str


class EventLog:
    """Append-only in-memory event log with a simple subscriber bus."""

    def __init__(self) -> None:
        self.events: list[PlanEvent] = []
        self._subscribers: list = []

    def subscribe(self, handler) -> None:
        self._subscribers.append(handler)

    def append(self, event: PlanEvent) -> None:
        self.events.append(event)
        for handler in self._subscribers:
            handler(event)

    def for_plan(self, plan_id: str) -> list[PlanEvent]:
        return [e for e in self.events if e.plan_id == plan_id]


def transition(plan: Plan, target: str, log: EventLog) -> Plan:
    """Move a plan to the next workflow state, enforcing the gates."""
    allowed = VALID_TRANSITIONS.get(plan.status, set())
    if target not in allowed:
        raise ValueError(f"cannot move plan from {plan.status} to {target}")
    if target == "APPROVED" and plan.unassigned:
        raise ValueError(
            f"cannot approve plan with {len(plan.unassigned)} unassigned shipment(s)")
    if target == "VALIDATED" and not plan.assignments:
        raise ValueError("cannot validate a plan with no assignments")
    previous = plan.status
    plan.status = target
    log.append(PlanEvent(plan.plan_id, "plan_transition",
                         f"{previous} -> {target}"))
    return plan
