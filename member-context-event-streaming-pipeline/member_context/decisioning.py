"""Next-best-action decisioning workflow (Temporal-style orchestration).

The NBA platform orchestrates each decision in Temporal: evaluate the
rules, pick the ranked action, check the action library and cooldowns,
deliver the action, and record the outcome — as a durable workflow
with an append-only execution log, bounded retries on transient
delivery failures, and an idempotency key so a re-run never delivers
the same decision twice.

This module models that workflow in plain Python. Delivery is a
callable the caller supplies (the demo uses a stub that always
succeeds; tests use a flaky stub to prove retries). No real Temporal
server, Node service, or member channel is called.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from .action_library import Action, ActionLibrary, DecisionHistory
from .rules_engine import DEFAULT_ACTION_ID, evaluate_rules, select_action
from .streaming import MemberContext

MAX_DELIVERY_ATTEMPTS = 3


@dataclass
class WorkflowStep:
    """One logged step of a decision workflow execution."""

    step: str
    status: str
    detail: str = ""
    recorded_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        return {
            "step": self.step,
            "status": self.status,
            "detail": self.detail,
            "recorded_at": self.recorded_at,
        }


@dataclass
class DecisionRecord:
    """The outcome of one member's next-best-action decision."""

    member_id: str
    as_of: str
    idempotency_key: str
    status: str  # COMPLETED | SKIPPED_COOLDOWN | NO_ACTION | FAILED
    action_id: str | None
    rule_id: str | None
    attempts: int
    steps: list[WorkflowStep] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "member_id": self.member_id,
            "as_of": self.as_of,
            "idempotency_key": self.idempotency_key,
            "status": self.status,
            "action_id": self.action_id,
            "rule_id": self.rule_id,
            "attempts": self.attempts,
            "steps": [s.to_dict() for s in self.steps],
        }


def idempotency_key(member_id: str, as_of: datetime, action_id: str) -> str:
    """Stable key: same member + day + action can only deliver once."""
    return f"{member_id}:{as_of.date().isoformat()}:{action_id}"


def _succeed(action: Action, member_id: str) -> bool:
    """Default delivery stub: the demo has no real channel to call."""
    return True


def run_decision(
    ctx: MemberContext,
    as_of: datetime,
    library: ActionLibrary,
    history: DecisionHistory,
    deliver: Callable[[Action, str], bool] | None = None,
) -> DecisionRecord:
    """Run one member's decision workflow end to end.

    Steps: evaluate rules → rank fires → try each ranked action in
    order until one passes the library + cooldown check → deliver
    with bounded retries → record the delivery. A member whose every
    ranked action is inside its cooldown ends SKIPPED_COOLDOWN; a
    member with no firing rule gets the default action.
    """
    deliver = deliver or _succeed
    steps: list[WorkflowStep] = []
    steps.append(WorkflowStep("evaluate_rules", "ok", "rules evaluated over point-in-time context"))
    fires = evaluate_rules(ctx)
    if not fires:
        steps.append(
            WorkflowStep("select_action", "ok", f"no rule fired; default action {DEFAULT_ACTION_ID}")
        )
        chosen_action = library.get(DEFAULT_ACTION_ID)
        chosen_rule_id = None
    else:
        steps.append(
            WorkflowStep(
                "select_action",
                "ok",
                f"{len(fires)} rule(s) fired; ranked {[f.rule.rule_id for f in fires]}",
            )
        )
        chosen_action = None
        chosen_rule_id = None
        for fire in fires:
            action = library.get(fire.rule.action_id)
            if action is None:
                steps.append(
                    WorkflowStep(
                        "cooldown_check", "skipped",
                        f"{fire.rule.action_id} not in action library",
                    )
                )
                continue
            if not history.eligible(action, ctx.member_id, as_of):
                steps.append(
                    WorkflowStep(
                        "cooldown_check", "skipped",
                        f"{action.action_id} inside {action.cooldown_days}d cooldown",
                    )
                )
                continue
            chosen_action = action
            chosen_rule_id = fire.rule.rule_id
            steps.append(
                WorkflowStep("cooldown_check", "ok", f"{action.action_id} eligible")
            )
            break
        if chosen_action is None:
            steps.append(
                WorkflowStep("deliver", "skipped", "all ranked actions inside cooldown")
            )
            return DecisionRecord(
                member_id=ctx.member_id,
                as_of=as_of.isoformat(),
                idempotency_key=f"{ctx.member_id}:{as_of.date().isoformat()}:none",
                status="SKIPPED_COOLDOWN",
                action_id=None,
                rule_id=None,
                attempts=0,
                steps=steps,
            )
    key = idempotency_key(ctx.member_id, as_of, chosen_action.action_id)
    attempts = 0
    delivered = False
    while attempts < MAX_DELIVERY_ATTEMPTS and not delivered:
        attempts += 1
        delivered = deliver(chosen_action, ctx.member_id)
        steps.append(
            WorkflowStep(
                "deliver", "ok" if delivered else "retry",
                f"attempt {attempts}/{MAX_DELIVERY_ATTEMPTS} via {chosen_action.channel}",
            )
        )
    if not delivered:
        steps.append(WorkflowStep("record_outcome", "failed", "delivery failed after retries"))
        return DecisionRecord(
            member_id=ctx.member_id,
            as_of=as_of.isoformat(),
            idempotency_key=key,
            status="FAILED",
            action_id=chosen_action.action_id,
            rule_id=chosen_rule_id,
            attempts=attempts,
            steps=steps,
        )
    history.record(ctx.member_id, chosen_action.action_id, as_of)
    steps.append(
        WorkflowStep("record_outcome", "ok", f"delivered {chosen_action.action_id}; outcome recorded")
    )
    return DecisionRecord(
        member_id=ctx.member_id,
        as_of=as_of.isoformat(),
        idempotency_key=key,
        status="COMPLETED",
        action_id=chosen_action.action_id,
        rule_id=chosen_rule_id,
        attempts=attempts,
        steps=steps,
    )


def run_nba_batch(
    contexts: list[MemberContext],
    as_of: datetime,
    library: ActionLibrary | None = None,
    history: DecisionHistory | None = None,
    deliver: Callable[[Action, str], bool] | None = None,
) -> list[DecisionRecord]:
    """Run the decision workflow for every member context in the batch."""
    library = library or ActionLibrary()
    history = history or DecisionHistory()
    return [run_decision(ctx, as_of, library, history, deliver) for ctx in contexts]
