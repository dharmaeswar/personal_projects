"""Distributed locking and per-tenant throttling.

Locks are lease-based with fencing tokens: a holder must present the token it
was issued, so a stale holder (whose lease expired and was taken over) cannot
release or renew a lock it no longer owns. Throttling is a per-tenant token
bucket that caps how fast a tenant can admit new tasks.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass


class LockError(ValueError):
    pass


@dataclass
class _Lease:
    owner: str
    token: str
    expires_tick: int


_tokens = itertools.count(1)


class LockManager:
    def __init__(self) -> None:
        self._leases: dict[str, _Lease] = {}

    def acquire(self, name: str, owner: str, ttl_ticks: int, now_tick: int) -> str | None:
        """Return a fencing token when the lock is free or expired, else None."""
        lease = self._leases.get(name)
        if lease is not None and lease.expires_tick > now_tick:
            return None
        token = f"{owner}-{next(_tokens)}"
        self._leases[name] = _Lease(owner, token, now_tick + ttl_ticks)
        return token

    def release(self, name: str, token: str) -> bool:
        """Only the current token holder can release. Returns False otherwise."""
        lease = self._leases.get(name)
        if lease is None or lease.token != token:
            return False
        del self._leases[name]
        return True

    def renew(self, name: str, token: str, ttl_ticks: int, now_tick: int) -> bool:
        lease = self._leases.get(name)
        if lease is None or lease.token != token or lease.expires_tick <= now_tick:
            return False
        lease.expires_tick = now_tick + ttl_ticks
        return True

    def holder(self, name: str, now_tick: int) -> str | None:
        lease = self._leases.get(name)
        if lease is None or lease.expires_tick <= now_tick:
            return None
        return lease.owner


class TokenBucket:
    """Refilling token bucket: `rate_per_tick` tokens arrive per tick, up to `burst`."""

    def __init__(self, rate_per_tick: float, burst: int) -> None:
        if rate_per_tick < 0 or burst < 1:
            raise ValueError("rate must be >= 0 and burst >= 1")
        self.rate = rate_per_tick
        self.burst = burst
        self.tokens = float(burst)
        self.last_tick = 0

    def allow(self, now_tick: int) -> bool:
        elapsed = max(0, now_tick - self.last_tick)
        self.tokens = min(float(self.burst), self.tokens + elapsed * self.rate)
        self.last_tick = now_tick
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False


class TenantThrottles:
    """One token bucket per tenant, created on first use."""

    def __init__(self, rate_per_tick: float = 1.0, burst: int = 5) -> None:
        self.rate = rate_per_tick
        self.burst = burst
        self._buckets: dict[str, TokenBucket] = {}

    def allow(self, tenant: str, now_tick: int) -> bool:
        bucket = self._buckets.setdefault(tenant, TokenBucket(self.rate, self.burst))
        return bucket.allow(now_tick)
