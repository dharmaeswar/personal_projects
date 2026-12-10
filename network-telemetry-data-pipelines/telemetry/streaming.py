"""Kafka-style streaming topic for device telemetry.

Models the semantics the role needs — partitions keyed by device id,
per-consumer-group committed offsets, at-least-once re-delivery and a
dead-letter queue after repeated failures — in-process, with no Kafka
broker called.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict

from .events import TelemetryEvent


def partition_for(device_id: str, partitions: int) -> int:
    digest = hashlib.sha256(device_id.encode()).hexdigest()
    return int(digest, 16) % partitions


class Topic:
    """A partitioned, append-only topic modelled on Kafka."""

    def __init__(self, name: str, partitions: int = 8):
        self.name = name
        self.partitions = partitions
        self._log: list[list[TelemetryEvent]] = [[] for _ in range(partitions)]
        self._offsets: dict[str, list[int]] = defaultdict(
            lambda: [0] * partitions)
        self.dlq: list[tuple[TelemetryEvent, str]] = []

    def produce(self, event: TelemetryEvent) -> tuple[int, int]:
        p = partition_for(event.device_id, self.partitions)
        self._log[p].append(event)
        return p, len(self._log[p]) - 1

    def produce_all(self, events: list[TelemetryEvent]) -> int:
        for ev in events:
            self.produce(ev)
        return len(events)

    def consume(self, group: str, max_records: int = 1000) -> list[TelemetryEvent]:
        """Consume uncommitted records for a group, in partition order."""
        out: list[TelemetryEvent] = []
        for p in range(self.partitions):
            start = self._offsets[group][p]
            for ev in self._log[p][start:start + max_records]:
                out.append(ev)
        return out

    def commit(self, group: str, event: TelemetryEvent) -> None:
        p = partition_for(event.device_id, self.partitions)
        idx = self._log[p].index(event)
        self._offsets[group][p] = max(self._offsets[group][p], idx + 1)

    def commit_all(self, group: str, events: list[TelemetryEvent]) -> None:
        for ev in events:
            self.commit(group, ev)

    def lag(self, group: str) -> int:
        return sum(len(self._log[p]) - self._offsets[group][p]
                   for p in range(self.partitions))

    def total(self) -> int:
        return sum(len(p) for p in self._log)

    def send_to_dlq(self, event: TelemetryEvent, reason: str) -> None:
        self.dlq.append((event, reason))
