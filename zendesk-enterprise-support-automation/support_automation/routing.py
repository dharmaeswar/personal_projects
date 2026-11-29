"""Routing: match tickets to the right group and agent.

Rules are data, not code paths: each rule names the product areas and
priorities it covers, the skills it needs, and the group it routes to.
Assignment is least-loaded eligible agent, so one agent never absorbs a
whole queue while a teammate sits idle. Escalation fires when a queue
passes its depth threshold.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .tickets import Priority, Ticket


@dataclass
class Agent:
    name: str
    skills: set[str]
    languages: set[str] = field(default_factory=lambda: {"en"})
    max_open: int = 20


@dataclass
class RoutingRule:
    name: str
    product_areas: set[str]
    priorities: set[Priority]
    required_skills: set[str]
    group: str
    language: str = "en"


@dataclass
class RoutingDecision:
    ticket_id: int
    group: str
    assignee: str | None
    rule: str
    reason: str


def route(ticket: Ticket, rules: list[RoutingRule], agents: list[Agent],
          open_counts: dict[str, int]) -> RoutingDecision:
    """Pick the first matching rule, then the least-loaded eligible agent."""
    for rule in rules:
        if ticket.product_area not in rule.product_areas:
            continue
        if ticket.priority not in rule.priorities:
            continue
        eligible = [
            a for a in agents
            if rule.required_skills <= a.skills
            and rule.language in a.languages
            and open_counts.get(a.name, 0) < a.max_open
        ]
        if not eligible:
            return RoutingDecision(
                ticket.id, rule.group, None, rule.name,
                "no eligible agent with capacity; queued to group",
            )
        chosen = min(eligible, key=lambda a: open_counts.get(a.name, 0))
        return RoutingDecision(
            ticket.id, rule.group, chosen.name, rule.name,
            f"least-loaded eligible agent ({open_counts.get(chosen.name, 0)} open)",
        )
    return RoutingDecision(
        ticket.id, "unassigned", None, "none",
        "no routing rule matched; needs triage",
    )


def apply_routing(ticket: Ticket, decision: RoutingDecision) -> None:
    ticket.group = decision.group
    ticket.assignee = decision.assignee
    ticket.add_tag(f"routed:{decision.group}")
    if decision.assignee is None:
        ticket.add_tag("needs-triage")


def needs_escalation(queue_depth: int, threshold: int,
                     oldest_wait_minutes: int, max_wait_minutes: int) -> bool:
    """Escalate when the queue is too deep or the oldest ticket waited too long."""
    return queue_depth > threshold or oldest_wait_minutes > max_wait_minutes


def default_rules() -> list[RoutingRule]:
    return [
        RoutingRule("billing-urgent", {"billing"}, {Priority.URGENT, Priority.HIGH},
                    {"billing"}, "billing-support"),
        RoutingRule("billing", {"billing"}, set(Priority),
                    {"billing"}, "billing-support"),
        RoutingRule("access-provisioning", {"access", "provisioning"},
                    set(Priority), {"provisioning"}, "it-access"),
        RoutingRule("platform", {"platform", "integrations"}, set(Priority),
                    {"platform"}, "platform-support"),
        RoutingRule("general", {"general"}, set(Priority),
                    {"support"}, "general-support"),
    ]
