"""Governance: hash-chained audit log and change management.

Every platform action lands in an append-only audit log where each entry
carries the hash of the previous entry, so a tampered or deleted entry
breaks the chain and is detectable. Changes to workflows, routing rules,
and SLA policies go through a change record: requested, reviewed,
approved, implemented — never straight to production.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


def _entry_hash(prev_hash: str, payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


@dataclass
class AuditEntry:
    seq: int
    actor: str
    action: str
    details: dict
    timestamp: str
    prev_hash: str
    entry_hash: str


class AuditLog:
    """Append-only, hash-chained audit log."""

    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    def record(self, actor: str, action: str, details: dict | None = None,
               timestamp: str | None = None) -> AuditEntry:
        details = details or {}
        ts = timestamp or datetime.now(timezone.utc).isoformat()
        prev = self.entries[-1].entry_hash if self.entries else "GENESIS"
        payload = {"seq": len(self.entries) + 1, "actor": actor,
                   "action": action, "details": details, "timestamp": ts}
        entry = AuditEntry(seq=len(self.entries) + 1, actor=actor, action=action,
                           details=details, timestamp=ts, prev_hash=prev,
                           entry_hash=_entry_hash(prev, payload))
        self.entries.append(entry)
        return entry

    def verify_chain(self) -> bool:
        """Recompute every hash; False means an entry was altered or removed."""
        prev = "GENESIS"
        for entry in self.entries:
            payload = {"seq": entry.seq, "actor": entry.actor,
                       "action": entry.action, "details": entry.details,
                       "timestamp": entry.timestamp}
            if entry.prev_hash != prev:
                return False
            if entry.entry_hash != _entry_hash(prev, payload):
                return False
            prev = entry.entry_hash
        return True

    def for_actor(self, actor: str) -> list[AuditEntry]:
        return [e for e in self.entries if e.actor == actor]

    def for_action(self, action: str) -> list[AuditEntry]:
        return [e for e in self.entries if e.action == action]


class ChangeStatus(str, Enum):
    REQUESTED = "requested"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    IMPLEMENTED = "implemented"
    REJECTED = "rejected"


ALLOWED_CHANGE_TRANSITIONS = {
    ChangeStatus.REQUESTED: {ChangeStatus.IN_REVIEW, ChangeStatus.REJECTED},
    ChangeStatus.IN_REVIEW: {ChangeStatus.APPROVED, ChangeStatus.REJECTED},
    ChangeStatus.APPROVED: {ChangeStatus.IMPLEMENTED},
    ChangeStatus.IMPLEMENTED: set(),
    ChangeStatus.REJECTED: set(),
}


@dataclass
class ChangeRecord:
    id: int
    title: str
    scope: str  # e.g. "routing", "sla-policy", "workflow"
    requested_by: str
    status: ChangeStatus = ChangeStatus.REQUESTED
    reviewed_by: str | None = None
    risk_note: str = ""

    def advance(self, new_status: ChangeStatus, actor: str) -> None:
        if new_status not in ALLOWED_CHANGE_TRANSITIONS[self.status]:
            raise ValueError(
                f"illegal change transition {self.status.value} -> "
                f"{new_status.value} for change {self.id}")
        if new_status in (ChangeStatus.IN_REVIEW, ChangeStatus.APPROVED):
            self.reviewed_by = actor
        self.status = new_status


def check_workflow_standards(workflow: dict) -> list[str]:
    """A workflow ships only with an owner, an SLA policy, and audit logging."""
    problems: list[str] = []
    if not workflow.get("owner"):
        problems.append("workflow has no owner")
    if not workflow.get("sla_policy"):
        problems.append("workflow has no SLA policy")
    if workflow.get("audit_logging") is not True:
        problems.append("workflow does not log to the audit log")
    if not workflow.get("steps"):
        problems.append("workflow has no steps")
    return problems
