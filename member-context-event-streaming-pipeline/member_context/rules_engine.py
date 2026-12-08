"""Next-best-action rules engine (Drools-style).

The NBA platform's rules engine is a Java/Drools rules engine in the
real stack. This module models its behaviour in plain Python: a seeded
rule set evaluated over one member's point-in-time context, with
salience (priority) ordering, a firing trace, and a single ranked
winner. Rules only read the context snapshot — they never see events
after the as-of time, so a decision can never leak the future.

Rule conditions use only fields of ``MemberContext`` (see streaming.py):
7-day event counts by type, sessions, channels, and days since the
last event. Every rule names the action it recommends and the reason
it fired, so a decision is always explainable after the fact.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .streaming import MemberContext

# Fallback action when no rule fires: preventive care is always a safe
# next step for an engaged member with no stronger signal.
DEFAULT_ACTION_ID = "action-06"


@dataclass(frozen=True)
class Rule:
    """One decision rule: a condition over member context + an action."""

    rule_id: str
    name: str
    priority: int  # salience: higher fires first
    action_id: str
    reason: str


@dataclass
class RuleFire:
    """A rule that fired for one member, with the evidence behind it."""

    rule: Rule
    member_id: str
    evidence: str

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule.rule_id,
            "rule_name": self.rule.name,
            "priority": self.rule.priority,
            "action_id": self.rule.action_id,
            "reason": self.rule.reason,
            "evidence": self.evidence,
            "member_id": self.member_id,
        }


def _care_search(ctx: MemberContext) -> bool:
    return ctx.event_counts_7d.get("care_search", 0) >= 2


def _claim_check(ctx: MemberContext) -> bool:
    return ctx.event_counts_7d.get("claim_status_check", 0) >= 1


def _agent_heavy(ctx: MemberContext) -> bool:
    return ctx.event_counts_7d.get("agent_message", 0) >= 2


def _plan_interest(ctx: MemberContext) -> bool:
    return (
        ctx.event_counts_7d.get("plan_browse", 0) >= 1
        or ctx.event_counts_7d.get("benefit_view", 0) >= 1
    )


def _gone_quiet(ctx: MemberContext) -> bool:
    return ctx.days_since_last_event is None or ctx.days_since_last_event > 5


def _highly_engaged(ctx: MemberContext) -> bool:
    return ctx.events_7d >= 10


# (rule, predicate, evidence template). Seeded rule set for the demo:
# each rule is a plain, reviewable business rule, not a learned model.
_RULES: list[tuple[Rule, object, str]] = [
    (
        Rule("R1", "repeated_care_search", 90, "action-01",
             "Member searched for care repeatedly in the last 7 days."),
        _care_search,
        "care_search_7d={n}",
    ),
    (
        Rule("R2", "claim_status_followup", 80, "action-04",
             "Member checked a claim status in the last 7 days."),
        _claim_check,
        "claim_status_check_7d={n}",
    ),
    (
        Rule("R3", "agent_conversation_followup", 70, "action-05",
             "Member messaged the health agent repeatedly in the last 7 days."),
        _agent_heavy,
        "agent_message_7d={n}",
    ),
    (
        Rule("R4", "plan_benefit_interest", 60, "action-03",
             "Member browsed plans or benefits in the last 7 days."),
        _plan_interest,
        "plan_browse_7d={n}, benefit_view_7d={n2}",
    ),
    (
        Rule("R5", "reengagement_nudge", 40, "action-08",
             "Member has gone quiet for more than 5 days."),
        _gone_quiet,
        "days_since_last_event={d}",
    ),
    (
        Rule("R6", "preventive_care_for_engaged", 30, "action-06",
             "Highly engaged member with no stronger signal."),
        _highly_engaged,
        "events_7d={n}",
    ),
]


def evaluate_rules(ctx: MemberContext) -> list[RuleFire]:
    """Evaluate every rule over one member's context, highest first.

    Returns all firing rules ordered by priority (salience) descending.
    An empty list means no rule fired and the caller falls back to the
    default action.
    """
    fires: list[RuleFire] = []
    for rule, predicate, template in _RULES:
        if predicate(ctx):
            if rule.rule_id == "R1":
                evidence = template.format(
                    n=ctx.event_counts_7d.get("care_search", 0)
                )
            elif rule.rule_id == "R2":
                evidence = template.format(
                    n=ctx.event_counts_7d.get("claim_status_check", 0)
                )
            elif rule.rule_id == "R3":
                evidence = template.format(
                    n=ctx.event_counts_7d.get("agent_message", 0)
                )
            elif rule.rule_id == "R4":
                evidence = template.format(
                    n=ctx.event_counts_7d.get("plan_browse", 0),
                    n2=ctx.event_counts_7d.get("benefit_view", 0),
                )
            elif rule.rule_id == "R5":
                evidence = template.format(d=ctx.days_since_last_event)
            else:
                evidence = template.format(n=ctx.events_7d)
            fires.append(RuleFire(rule=rule, member_id=ctx.member_id, evidence=evidence))
    fires.sort(key=lambda f: f.rule.priority, reverse=True)
    return fires


def select_action(fires: list[RuleFire]) -> RuleFire | None:
    """The ranked winner: the highest-priority firing rule, if any."""
    return fires[0] if fires else None


def all_rules() -> list[Rule]:
    """The seeded rule set, in priority order."""
    return [rule for rule, _, _ in sorted(_RULES, key=lambda r: r[0].priority, reverse=True)]
