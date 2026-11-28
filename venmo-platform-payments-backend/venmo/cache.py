"""Redis-shaped cache: key/value store with TTL, plus the two uses the
platform needs — cached balance reads and the idempotency-key store.

In-process only, with an injectable clock so tests can expire keys
without sleeping. This is not a Redis client and talks to no server.
"""
from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class _Item:
    value: object
    expires_at: float | None


class RedisCache:
    def __init__(self, clock=time.time) -> None:
        self._store: dict[str, _Item] = {}
        self._clock = clock
        self.hits = 0
        self.misses = 0

    def set(self, key: str, value, ttl_seconds: float | None = None) -> None:
        expires = None if ttl_seconds is None else self._clock() + ttl_seconds
        self._store[key] = _Item(value, expires)

    def get(self, key: str):
        item = self._store.get(key)
        if item is None:
            self.misses += 1
            return None
        if item.expires_at is not None and self._clock() >= item.expires_at:
            del self._store[key]
            self.misses += 1
            return None
        self.hits += 1
        return item.value

    def delete(self, key: str) -> bool:
        return self._store.pop(key, None) is not None

    def incr(self, key: str, amount: int = 1) -> int:
        current = self.get(key)
        new_value = (int(current) if current is not None else 0) + amount
        # Keep the original TTL by re-storing without one only if unset.
        item = self._store.get(key)
        ttl = None if item is None or item.expires_at is None else max(
            0.0, item.expires_at - self._clock())
        self.set(key, new_value, ttl_seconds=ttl)
        return new_value

    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0
