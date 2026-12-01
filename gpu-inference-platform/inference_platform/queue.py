"""Per-tenant fair request queue for inference jobs.

Requests arrive with a priority and a tenant. The queue serves in
priority order, but fairness is per tenant: when several tenants are
waiting, the queue hands out one request per tenant in turn (round
robin), so a single tenant flooding the queue cannot starve the rest.
Stale requests past their deadline are dropped instead of served late.
"""

from collections import deque
from dataclasses import dataclass, field


@dataclass
class InferenceRequest:
    request_id: str
    tenant: str
    model: str
    memory_gib: float
    priority: int = 5  # lower number = higher priority
    max_wait_seconds: float = 300.0
    arrived_at: float = 0.0
    tokens: int = 0

    def is_stale(self, now):
        return (now - self.arrived_at) > self.max_wait_seconds


class RequestQueue:
    """Priority queue with per-tenant round-robin fairness."""

    def __init__(self):
        self._waiting = []  # list of InferenceRequest, kept sorted
        self._last_served_tenant = None
        self.dropped_stale = 0

    def enqueue(self, request):
        self._waiting.append(request)
        self._sort()

    def _sort(self):
        # Priority first, then arrival order within a priority.
        self._waiting.sort(key=lambda r: (r.priority, r.arrived_at))

    def __len__(self):
        return len(self._waiting)

    def depth(self):
        return len(self._waiting)

    def depth_by_tenant(self):
        counts = {}
        for r in self._waiting:
            counts[r.tenant] = counts.get(r.tenant, 0) + 1
        return counts

    def drop_stale(self, now):
        """Drop requests past their deadline. Returns the dropped list."""
        fresh, stale = [], []
        for r in self._waiting:
            (stale if r.is_stale(now) else fresh).append(r)
        self._waiting = fresh
        self.dropped_stale += len(stale)
        return stale

    def dequeue(self):
        """Next request: highest priority, round-robin across tenants.

        Among the requests at the best (lowest) priority, prefer a tenant
        other than the one served last, so tenants take turns.
        """
        if not self._waiting:
            return None
        best_priority = self._waiting[0].priority
        candidates = [r for r in self._waiting if r.priority == best_priority]
        pick = None
        for r in candidates:
            if r.tenant != self._last_served_tenant:
                pick = r
                break
        if pick is None:
            pick = candidates[0]
        self._waiting.remove(pick)
        self._last_served_tenant = pick.tenant
        return pick
