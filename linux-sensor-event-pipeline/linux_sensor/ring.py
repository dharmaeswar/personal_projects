"""Bounded ring buffer: the sensor's ingest queue.

A sensor that processes thousands of events per second cannot block the
producer when the consumer lags — but it also cannot silently lose
events. This ring buffer is bounded (fixed capacity), thread-safe, and
counts every drop, so backpressure and loss are visible in metrics
instead of hidden.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass


@dataclass
class RingStats:
    enqueued: int = 0
    dequeued: int = 0
    dropped: int = 0  # events lost because the buffer was full

    @property
    def loss_rate(self) -> float:
        total = self.enqueued + self.dropped
        return self.dropped / total if total else 0.0


class RingBuffer:
    """Fixed-capacity FIFO queue with drop accounting.

    `put` never blocks: when full it drops the *newest* event (the
    sensor keeps the oldest, already-ordered work) and increments
    `dropped`. `get` blocks until an event arrives or the buffer is
    closed. `close` wakes all waiters; `get` then returns None once
    drained.
    """

    def __init__(self, capacity: int):
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = capacity
        self._buf: deque = deque()
        self._lock = threading.Lock()
        self._not_empty = threading.Condition(self._lock)
        self._closed = False
        self.stats = RingStats()

    def put(self, item) -> bool:
        """Enqueue `item`. Returns False (and counts a drop) if full."""
        with self._lock:
            if self._closed:
                raise RuntimeError("put to closed RingBuffer")
            if len(self._buf) >= self.capacity:
                self.stats.dropped += 1
                return False
            self._buf.append(item)
            self.stats.enqueued += 1
            self._not_empty.notify()
            return True

    def get(self):
        """Block for the next event; None means closed and drained."""
        with self._not_empty:
            while not self._buf and not self._closed:
                self._not_empty.wait()
            if not self._buf:
                return None
            item = self._buf.popleft()
            self.stats.dequeued += 1
            return item

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._not_empty.notify_all()

    def __len__(self) -> int:
        with self._lock:
            return len(self._buf)
