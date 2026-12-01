"""Telemetry batching: ship findings + event summaries to the cloud.

A sensor cannot send one HTTP call per event at thousands of events
per second. The batcher accumulates records and flushes on size or on
a time deadline, retries a failed flush with backoff, and counts
unsent records instead of dropping them silently. The "cloud" here is
a local sink object so the whole path is testable offline.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class BatchStats:
    flushed_batches: int = 0
    flushed_records: int = 0
    failed_flushes: int = 0
    lost_records: int = 0  # records dropped after retries exhausted


class ListSink:
    """In-memory stand-in for the cloud endpoint (testable, no network)."""

    def __init__(self, fail_times: int = 0):
        self.received: list[dict] = []
        self.fail_times = fail_times  # fail the first N flush attempts
        self.attempts = 0

    def send(self, batch: list[dict]) -> bool:
        self.attempts += 1
        if self.attempts <= self.fail_times:
            return False
        self.received.extend(batch)
        return True


class TelemetryBatcher:
    """Size-or-time batcher with retry + backoff and loss accounting."""

    def __init__(self, sink: ListSink, batch_size: int = 50,
                 flush_interval_s: float = 5.0, max_retries: int = 3):
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        self.sink = sink
        self.batch_size = batch_size
        self.flush_interval_s = flush_interval_s
        self.max_retries = max_retries
        self._pending: list[dict] = []
        self._last_flush = time.monotonic()
        self.stats = BatchStats()

    def add(self, record: dict) -> None:
        self._pending.append(record)
        if len(self._pending) >= self.batch_size:
            self.flush()

    def flush(self) -> None:
        if not self._pending:
            self._last_flush = time.monotonic()
            return
        batch, self._pending = self._pending, []
        for attempt in range(self.max_retries + 1):
            if self.sink.send(batch):
                self.stats.flushed_batches += 1
                self.stats.flushed_records += len(batch)
                break
            self.stats.failed_flushes += 1
            time.sleep(0.01 * (2 ** attempt))  # tiny backoff; demo scale
        else:
            self.stats.lost_records += len(batch)
        self._last_flush = time.monotonic()

    def maybe_flush(self) -> None:
        if (self._pending and
                time.monotonic() - self._last_flush >= self.flush_interval_s):
            self.flush()

    def close(self) -> None:
        self.flush()
