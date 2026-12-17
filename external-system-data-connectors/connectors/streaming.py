"""Kafka / Flink-style streaming: keyed partitions, offsets, consumer
groups with at-least-once redelivery and a dead-letter queue, plus
event-time watermarks with allowed lateness.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


@dataclass
class Record:
    key: str
    value: dict
    event_ts: int
    partition: int = 0
    offset: int = 0
    attempts: int = 0


class Topic:
    """An append-only topic split into N partitions by key hash."""

    def __init__(self, name: str, partitions: int = 3):
        self.name = name
        self.partitions = partitions
        self._log: list[list[Record]] = [[] for _ in range(partitions)]

    def _partition_for(self, key: str) -> int:
        digest = hashlib.sha256(key.encode()).hexdigest()
        return int(digest, 16) % self.partitions

    def produce(self, key: str, value: dict, event_ts: int) -> Record:
        partition = self._partition_for(key)
        record = Record(
            key=key, value=value, event_ts=event_ts,
            partition=partition, offset=len(self._log[partition]),
        )
        self._log[partition].append(record)
        return record

    def read(self, partition: int, offset: int) -> list[Record]:
        return self._log[partition][offset:]

    @property
    def size(self) -> int:
        return sum(len(p) for p in self._log)


class ConsumerGroup:
    """Consumes with committed offsets; failed records retry, then DLQ."""

    MAX_ATTEMPTS = 3

    def __init__(self, topic: Topic, group: str):
        self.topic = topic
        self.group = group
        self.committed: dict[int, int] = {p: 0 for p in range(topic.partitions)}
        self.dlq: list[Record] = []
        self.processed = 0

    def poll(self, max_records: int = 10) -> list[Record]:
        out: list[Record] = []
        for partition in range(self.topic.partitions):
            for record in self.topic.read(partition, self.committed[partition]):
                if len(out) >= max_records:
                    return out
                out.append(record)
        return out

    def process(self, record: Record, handler) -> bool:
        """Run handler; on failure retry in place, then DLQ after 3 tries."""
        try:
            handler(record)
        except Exception:
            record.attempts += 1
            if record.attempts >= self.MAX_ATTEMPTS:
                self.dlq.append(record)
                self.committed[record.partition] = record.offset + 1
                return False
            return False
        self.processed += 1
        self.committed[record.partition] = record.offset + 1
        return True


def exactly_once_dedupe(records: list[Record]) -> list[Record]:
    """Drop re-delivered records: first (partition, offset) wins."""
    seen: set[tuple[int, int]] = set()
    out: list[Record] = []
    for record in records:
        marker = (record.partition, record.offset)
        if marker in seen:
            continue
        seen.add(marker)
        out.append(record)
    return out


class WatermarkTracker:
    """Event-time watermark: max event time seen minus allowed lateness."""

    def __init__(self, allowed_lateness: int = 0):
        self.allowed_lateness = allowed_lateness
        self.max_event_ts = 0

    def observe(self, event_ts: int) -> None:
        self.max_event_ts = max(self.max_event_ts, event_ts)

    @property
    def watermark(self) -> int:
        return self.max_event_ts - self.allowed_lateness

    def is_late(self, event_ts: int) -> bool:
        return event_ts < self.watermark
