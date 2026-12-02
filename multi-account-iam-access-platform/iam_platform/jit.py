"""Just-in-time (JIT) access: request, approve, grant, expire, revoke.

A grant is time-boxed: it is only usable between its start and expiry,
and only after a different person approved it (separation of duties).
Expired grants are swept to revoked so nothing stays standing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass
class JITRequest:
    request_id: str
    requester: str
    role_arn: str
    account_id: str
    actions: list[str]
    duration_minutes: int
    reason: str
    status: str = "pending"  # pending | approved | denied | revoked | expired
    approver: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime | None = None

    def is_active(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        return (self.status == "approved" and self.expires_at is not None
                and self.created_at <= now < self.expires_at)

    def is_expired(self, now: datetime | None = None) -> bool:
        now = now or datetime.now(timezone.utc)
        return (self.status == "approved" and self.expires_at is not None
                and now >= self.expires_at)


class JITStore:
    """In-memory store for JIT access requests."""

    def __init__(self):
        self.requests: dict[str, JITRequest] = {}
        self._counter = 0

    def request_access(self, requester: str, role_arn: str, account_id: str,
                       actions: list[str], duration_minutes: int, reason: str,
                       now: datetime | None = None) -> JITRequest:
        if duration_minutes <= 0 or duration_minutes > 8 * 60:
            raise ValueError("duration must be 1-480 minutes")
        if not actions:
            raise ValueError("at least one action is required")
        if not reason.strip():
            raise ValueError("a reason is required")
        self._counter += 1
        req = JITRequest(
            request_id=f"jit-{self._counter:04d}",
            requester=requester,
            role_arn=role_arn,
            account_id=account_id,
            actions=list(actions),
            duration_minutes=duration_minutes,
            reason=reason,
            created_at=now or datetime.now(timezone.utc),
        )
        self.requests[req.request_id] = req
        return req

    def approve(self, request_id: str, approver: str,
                now: datetime | None = None) -> JITRequest:
        req = self._get(request_id)
        if req.status != "pending":
            raise ValueError(f"cannot approve a {req.status} request")
        if approver == req.requester:
            raise ValueError("approver must differ from requester (separation of duties)")
        req.status = "approved"
        req.approver = approver
        start = now or datetime.now(timezone.utc)
        req.expires_at = start + timedelta(minutes=req.duration_minutes)
        return req

    def deny(self, request_id: str, approver: str) -> JITRequest:
        req = self._get(request_id)
        if req.status != "pending":
            raise ValueError(f"cannot deny a {req.status} request")
        if approver == req.requester:
            raise ValueError("approver must differ from requester (separation of duties)")
        req.status = "denied"
        req.approver = approver
        return req

    def revoke(self, request_id: str) -> JITRequest:
        req = self._get(request_id)
        if req.status not in ("approved", "pending"):
            raise ValueError(f"cannot revoke a {req.status} request")
        req.status = "revoked"
        return req

    def sweep_expired(self, now: datetime | None = None) -> list[str]:
        """Move approved-but-expired grants to expired; return their ids."""
        swept = []
        for req in self.requests.values():
            if req.is_expired(now):
                req.status = "expired"
                swept.append(req.request_id)
        return swept

    def active_grants(self, now: datetime | None = None) -> list[JITRequest]:
        return [r for r in self.requests.values() if r.is_active(now)]

    def standing_access_count(self) -> int:
        """Approved grants with no expiry would be standing access; JIT has none."""
        return sum(1 for r in self.requests.values()
                   if r.status == "approved" and r.expires_at is None)

    def _get(self, request_id: str) -> JITRequest:
        try:
            return self.requests[request_id]
        except KeyError:
            raise ValueError(f"unknown JIT request: {request_id}") from None
