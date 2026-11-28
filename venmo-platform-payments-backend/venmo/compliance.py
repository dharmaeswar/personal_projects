"""Compliance: payment screening and the audit trail.

Screens every payment before money moves: blocked-payee list (the shape
of sanctions screening), velocity limits, and large-amount review flags.
The blocked list here holds synthetic test identifiers only. Nothing in
this module calls a sanctions vendor or a regulator.

The audit trail is append-only and hash-chained: each entry records the
SHA-256 of the previous entry, so tampering with an earlier entry breaks
the chain. `verify_chain()` detects that.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

# Synthetic test identifiers only — no real persons or entities.
BLOCKED_PAYEES = {"usr_blocked_001", "blocked-merchant-test"}

VELOCITY_MAX_PER_HOUR = 20
REVIEW_THRESHOLD = Decimal("5000.00")


@dataclass
class ScreenResult:
    allowed: bool
    review: bool = False
    reasons: list = field(default_factory=list)


@dataclass
class AuditEntry:
    seq: int
    event: str
    detail: dict
    prev_hash: str
    hash: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class Compliance:
    def __init__(self) -> None:
        self.audit: list[AuditEntry] = []
        self._recent: list[tuple[str, float]] = []  # (user_id, epoch seconds)
        self._clock = __import__("time").time

    def screen(self, sender: str, recipient: str, amount: Decimal,
               now: float | None = None) -> ScreenResult:
        now = self._clock() if now is None else now
        reasons: list[str] = []
        review = False
        if recipient in BLOCKED_PAYEES or sender in BLOCKED_PAYEES:
            return ScreenResult(False, reasons=["payee on blocked list"])
        # Velocity: count this sender's payments in the last hour.
        self._recent = [(u, t) for u, t in self._recent if now - t < 3600]
        sent_last_hour = sum(1 for u, _ in self._recent if u == sender)
        if sent_last_hour >= VELOCITY_MAX_PER_HOUR:
            return ScreenResult(False, reasons=[
                f"velocity limit: {sent_last_hour} payments in the last hour"])
        if amount >= REVIEW_THRESHOLD:
            review = True
            reasons.append(f"amount {amount} at or above review threshold {REVIEW_THRESHOLD}")
        self._recent.append((sender, now))
        return ScreenResult(True, review=review, reasons=reasons)

    def record(self, event: str, detail: dict) -> AuditEntry:
        prev = self.audit[-1].hash if self.audit else "GENESIS"
        body = json.dumps({"seq": len(self.audit) + 1, "event": event,
                           "detail": detail, "prev": prev}, sort_keys=True)
        digest = hashlib.sha256(body.encode()).hexdigest()
        entry = AuditEntry(seq=len(self.audit) + 1, event=event,
                           detail=dict(detail), prev_hash=prev, hash=digest)
        self.audit.append(entry)
        return entry

    def verify_chain(self) -> bool:
        prev = "GENESIS"
        for entry in self.audit:
            if entry.prev_hash != prev:
                return False
            body = json.dumps({"seq": entry.seq, "event": entry.event,
                               "detail": entry.detail, "prev": entry.prev_hash},
                              sort_keys=True)
            if hashlib.sha256(body.encode()).hexdigest() != entry.hash:
                return False
            prev = entry.hash
        return True
