"""Opportunity stage workflow: guarded transitions plus an audit trail.

A sales opportunity moves forward through prospecting, qualification,
proposal, negotiation, then closes won or lost. Closed stages are terminal.
Every transition is written to an append-only audit log so a reviewer can
replay exactly how a deal got where it is.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .models import STAGES, TERMINAL_STAGES

# Forward-only moves; a deal may also be marked lost from any open stage.
ALLOWED = {
    "prospecting": {"qualification", "closed_lost"},
    "qualification": {"proposal", "closed_lost"},
    "proposal": {"negotiation", "closed_lost"},
    "negotiation": {"closed_won", "closed_lost"},
    "closed_won": set(),
    "closed_lost": set(),
}


class AuditLog:
    """Append-only log: actor + action + aggregate + detail, in order."""

    def __init__(self):
        self.entries: list[dict] = []

    def record(self, *, actor, action, aggregate_id, detail=""):
        self.entries.append({
            "at": datetime.now(timezone.utc).isoformat(),
            "actor": actor,
            "action": action,
            "aggregate_id": aggregate_id,
            "detail": detail,
        })

    def for_aggregate(self, aggregate_id: str) -> list[dict]:
        return [e for e in self.entries if e["aggregate_id"] == aggregate_id]


def transition(opportunity, new_stage: str, *, actor: str, audit: AuditLog):
    """Move an opportunity to a new stage, enforcing the state machine."""
    if new_stage not in STAGES:
        raise ValueError(f"unknown stage: {new_stage!r}")
    if opportunity.stage in TERMINAL_STAGES:
        raise ValueError(
            f"opportunity {opportunity.id} is {opportunity.stage} (terminal); "
            "it cannot move to another stage"
        )
    if new_stage not in ALLOWED[opportunity.stage]:
        raise ValueError(
            f"cannot move from {opportunity.stage} to {new_stage}; "
            f"allowed next stages: {sorted(ALLOWED[opportunity.stage])}"
        )
    old = opportunity.stage
    opportunity.stage = new_stage
    audit.record(actor=actor, action="stage_transition",
                 aggregate_id=opportunity.id,
                 detail=f"{old} -> {new_stage}")
    return opportunity
