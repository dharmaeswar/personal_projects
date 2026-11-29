"""Append-only audit log for the trading data workbench.

Every order decision the store makes — placed, replayed, or rejected by a
business rule — is recorded here in sequence, so a reviewer can reconstruct
exactly what happened and when. This is the control a bank's standards
expect around order handling: a complete, tamper-evident trail, not a
best-effort log file.

Each entry carries a SHA-256 hash chained to the previous entry's hash, so
editing, deleting, or reordering an earlier entry breaks ``verify()``.
The log is in-memory for the demo service; the hash chain is the mechanism
being demonstrated, not a claim of durable storage.

Entries deliberately contain no account-holder, balance, or client data —
only the order facts needed to audit the decision.
"""

import hashlib
import json
from datetime import datetime, timezone

GENESIS_HASH = "0" * 64


def _entry_hash(seq, ts, action, actor, details, prev_hash):
    payload = json.dumps(
        {
            "seq": seq,
            "ts": ts,
            "action": action,
            "actor": actor,
            "details": details,
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class AuditLog:
    """Append-only, hash-chained record of order decisions."""

    def __init__(self):
        self._entries = []
        self._last_hash = GENESIS_HASH

    def record(self, action, details, actor="api"):
        """Append one entry and return it. Entries cannot be edited later."""
        ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        entry = {
            "seq": len(self._entries) + 1,
            "ts": ts,
            "action": action,
            "actor": actor,
            "details": details,
            "prev_hash": self._last_hash,
        }
        entry["hash"] = _entry_hash(
            entry["seq"], ts, action, actor, details, self._last_hash
        )
        self._last_hash = entry["hash"]
        self._entries.append(entry)
        return dict(entry)

    def entries(self):
        """A copy of every entry, in sequence order."""
        return [dict(e) for e in self._entries]

    def verify(self):
        """Recompute the chain. True only if no entry was altered."""
        prev = GENESIS_HASH
        for i, entry in enumerate(self._entries):
            if entry["seq"] != i + 1:
                return False
            if entry["prev_hash"] != prev:
                return False
            expected = _entry_hash(
                entry["seq"], entry["ts"], entry["action"], entry["actor"],
                entry["details"], entry["prev_hash"],
            )
            if entry["hash"] != expected:
                return False
            prev = entry["hash"]
        return True
