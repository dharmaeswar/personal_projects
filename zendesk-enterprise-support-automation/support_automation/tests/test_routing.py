from support_automation.routing import (
    Agent, RoutingRule, apply_routing, default_rules, needs_escalation, route,
)
from support_automation.tickets import Priority, TicketStore


def _ticket(store, **over):
    payload = {"subject": "Invoice is wrong", "requester_email": "c@example.com",
               "product_area": "billing", "priority": "high"}
    payload.update(over)
    return store.create(payload)


def test_routes_to_matching_group_and_least_loaded():
    store = TicketStore()
    ticket = _ticket(store)
    agents = [Agent("amy", {"billing"}), Agent("ben", {"billing"})]
    decision = route(ticket, default_rules(), agents, {"amy": 5, "ben": 1})
    assert decision.group == "billing-support"
    assert decision.assignee == "ben"
    assert decision.rule == "billing-urgent"


def test_skips_agent_at_capacity():
    store = TicketStore()
    ticket = _ticket(store)
    agents = [Agent("amy", {"billing"}, max_open=2)]
    decision = route(ticket, default_rules(), agents, {"amy": 2})
    assert decision.assignee is None
    assert "capacity" in decision.reason


def test_no_rule_match_goes_to_triage():
    store = TicketStore()
    ticket = _ticket(store, product_area="mystery-area")
    decision = route(ticket, default_rules(), [Agent("amy", {"billing"})], {})
    assert decision.group == "unassigned"
    assert decision.assignee is None


def test_apply_routing_tags_unassigned_for_triage():
    store = TicketStore()
    ticket = _ticket(store, product_area="mystery-area")
    decision = route(ticket, default_rules(), [Agent("amy", {"billing"})], {})
    apply_routing(ticket, decision)
    assert ticket.group == "unassigned"
    assert "needs-triage" in ticket.tags


def test_rule_requires_skills():
    store = TicketStore()
    ticket = _ticket(store, product_area="access")
    agents = [Agent("amy", {"billing"})]
    decision = route(ticket, default_rules(), agents, {})
    assert decision.assignee is None  # no agent has provisioning skill


def test_language_must_match():
    store = TicketStore()
    ticket = _ticket(store)
    rule = RoutingRule("billing-es", {"billing"}, set(Priority), {"billing"},
                       "billing-es", language="es")
    agents = [Agent("amy", {"billing"}, languages={"en"})]
    decision = route(ticket, [rule], agents, {})
    assert decision.assignee is None


def test_escalation_on_depth_and_wait():
    assert needs_escalation(50, 40, 10, 60) is True
    assert needs_escalation(10, 40, 90, 60) is True
    assert needs_escalation(10, 40, 10, 60) is False


def test_default_rules_cover_billing_access_platform():
    groups = {r.group for r in default_rules()}
    assert {"billing-support", "it-access", "platform-support"} <= groups
