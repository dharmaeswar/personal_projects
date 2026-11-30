"""Mocked bindings for local dev and tests: KV, Queue, plain vars.

The real Workers platform gives a handler KV namespaces and queues. Locally
the authoring tool stands in fakes with the same read/write shape, so a
handler can be exercised end to end without any cloud account. KV entries
support TTL; the queue is FIFO with a visible dead-letter list.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class _KVEntry:
    value: str
    expires_at: float | None = None


class MockKV:
    """In-memory KV namespace with optional per-key TTL (seconds)."""

    def __init__(self, clock=time.time):
        self._store: dict[str, _KVEntry] = {}
        self._clock = clock

    def put(self, key: str, value: str, ttl_seconds: float | None = None) -> None:
        expires = None
        if ttl_seconds is not None:
            expires = self._clock() + ttl_seconds
        self._store[key] = _KVEntry(value=value, expires_at=expires)

    def get(self, key: str) -> str | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        if entry.expires_at is not None and self._clock() >= entry.expires_at:
            del self._store[key]
            return None
        return entry.value

    def delete(self, key: str) -> bool:
        return self._store.pop(key, None) is not None

    def list(self, prefix: str = "") -> list[str]:
        now = self._clock()
        live = []
        for key, entry in list(self._store.items()):
            if entry.expires_at is not None and now >= entry.expires_at:
                del self._store[key]
                continue
            if key.startswith(prefix):
                live.append(key)
        return sorted(live)


class MockQueue:
    """FIFO queue with a max-delivery dead-letter list."""

    def __init__(self, max_deliveries: int = 3):
        self._messages: list[dict] = []
        self.dead_letter: list[dict] = []
        self.max_deliveries = max_deliveries

    def send(self, body: str) -> None:
        self._messages.append({"body": body, "attempts": 0})

    def receive(self) -> dict | None:
        if not self._messages:
            return None
        msg = self._messages.pop(0)
        msg["attempts"] += 1
        if msg["attempts"] > self.max_deliveries:
            self.dead_letter.append(msg)
            return self.receive()
        return msg

    def ack(self, msg: dict) -> None:
        # Already removed on receive; ack is a no-op that records intent.
        return None

    def nack(self, msg: dict) -> None:
        if msg["attempts"] >= self.max_deliveries:
            self.dead_letter.append(msg)
        else:
            self._messages.append(msg)

    def depth(self) -> int:
        return len(self._messages)


@dataclass
class Bindings:
    """All bindings a local worker run gets."""

    kv: dict[str, MockKV] = field(default_factory=dict)
    queues: dict[str, MockQueue] = field(default_factory=dict)
    vars: dict[str, str] = field(default_factory=dict)

    def kv_namespace(self, binding: str) -> MockKV:
        return self.kv.setdefault(binding, MockKV())

    def queue(self, binding: str) -> MockQueue:
        return self.queues.setdefault(binding, MockQueue())
