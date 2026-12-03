"""Content-hash build cache: unchanged inputs skip the rebuild."""
from __future__ import annotations

import hashlib


def content_hash(files: dict) -> str:
    """SHA-256 over sorted (name, content) pairs, so key order is stable."""
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        h.update(files[name].encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


class BuildCache:
    """Small in-memory cache with FIFO eviction and hit/miss counters."""

    def __init__(self, max_entries: int = 100):
        self.max_entries = max_entries
        self._store: dict = {}
        self.hits = 0
        self.misses = 0

    def lookup(self, key: str):
        if key in self._store:
            self.hits += 1
            return self._store[key]
        self.misses += 1
        return None

    def put(self, key: str, value):
        if key not in self._store and len(self._store) >= self.max_entries:
            self._store.pop(next(iter(self._store)))
        self._store[key] = value

    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0
