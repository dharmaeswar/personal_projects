"""PHI handling: masking and the append-only audit trail.

HIPAA-shaped handling for demo data: member identifiers are masked to
their last four characters before they reach a log, a statement, or an
API response, and every mutation writes an audit entry (actor, action,
entity, timestamp) that is append-only — entries are never edited or
deleted in place.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


def mask_member_id(member_id: str) -> str:
    """Show only the last 4 characters of a member id, e.g. MBR-000123 -> ***0123."""
    if len(member_id) <= 4:
        return "****"
    return "***" + member_id[-4:]


@dataclass(frozen=True)
class AuditEntry:
    actor: str
    action: str
    entity_id: str
    timestamp: float = field(default_factory=time.time)


class AuditLog:
    def __init__(self):
        self._entries: list[AuditEntry] = []

    def record(self, actor: str, action: str, entity_id: str) -> AuditEntry:
        entry = AuditEntry(actor=actor, action=action, entity_id=entity_id)
        self._entries.append(entry)
        return entry

    def entries(self) -> list[AuditEntry]:
        return list(self._entries)
