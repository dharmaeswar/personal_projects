"""Append-only audit trail: every guardrail decision is recorded with the
actor, the action, the decision, and the reason. Entries are immutable
once appended; the log serializes to JSON lines for review.
"""

import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class AuditEntry:
    step: int
    actor: str
    account_id: str
    action: str
    decision: str  # ALLOWED, DENIED, HELD, REPLAY, EXECUTED
    reason: str
    detail: str = ""


class AuditLog:
    def __init__(self):
        self.entries = []

    def record(self, step, actor, account_id, action, decision, reason,
               detail=""):
        entry = AuditEntry(
            step=step,
            actor=actor,
            account_id=account_id,
            action=action,
            decision=decision,
            reason=reason,
            detail=detail,
        )
        self.entries.append(entry)
        return entry

    def for_account(self, account_id):
        return [e for e in self.entries if e.account_id == account_id]

    def decisions(self, decision):
        return [e for e in self.entries if e.decision == decision]

    def to_jsonl(self):
        return "\n".join(
            json.dumps(asdict(e), sort_keys=True) for e in self.entries
        )
