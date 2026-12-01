"""Small TTL cache used to cut latency and paid provider calls."""

import time


class TTLCache:
    """In-memory cache with per-entry expiry and hit/miss counters."""

    def __init__(self, ttl_seconds=300):
        self.ttl_seconds = ttl_seconds
        self._store = {}
        self.hits = 0
        self.misses = 0

    def get(self, key):
        entry = self._store.get(key)
        if entry is None:
            self.misses += 1
            return None
        value, expires_at = entry
        if time.time() > expires_at:
            del self._store[key]
            self.misses += 1
            return None
        self.hits += 1
        return value

    def put(self, key, value):
        self._store[key] = (value, time.time() + self.ttl_seconds)

    def invalidate(self, key):
        self._store.pop(key, None)

    @property
    def hit_rate(self):
        total = self.hits + self.misses
        return round(self.hits / total, 3) if total else 0.0

    @property
    def size(self):
        return len(self._store)
