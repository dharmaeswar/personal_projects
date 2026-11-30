"""Kafka / Pub/Sub-style streaming topic, modelled in plain Python.

No broker runs here. The topic models the semantics the PayPal JD names —
event-driven architecture with Kafka or Pub/Sub: partitions keyed by
user, offsets per consumer group, at-least-once delivery (an uncommitted
batch is re-delivered), and a dead-letter queue after 3 failed deliveries.
Every method names the real broker operation it mirrors.
"""
from __future__ import annotations

import hashlib

MAX_DELIVERIES = 3


def _partition_key(user_id: str, partitions: int) -> int:
    digest = hashlib.sha256(user_id.encode()).hexdigest()
    return int(digest, 16) % partitions


class Topic:
    """An append-only log split into partitions, like a Kafka topic."""

    def __init__(self, name: str, partitions: int = 6):
        self.name = name
        self.partitions = partitions
        # partition -> list of (offset, event); offset is per-partition.
        self._log: dict[int, list[tuple[int, dict]]] = {p: [] for p in range(partitions)}
        self._delivery_count: dict[str, int] = {}
        self.dead_letter: list[dict] = []

    def produce(self, event: dict) -> tuple[int, int]:
        """Append an event; returns (partition, offset). Mirrors produce()."""
        partition = _partition_key(event["user_id"], self.partitions)
        offset = len(self._log[partition])
        self._log[partition].append((offset, event))
        return partition, offset

    def poll(self, group: "ConsumerGroup", max_records: int = 100) -> list[dict]:
        """Fetch the next uncommitted records for a group, in offset order.

        Mirrors poll(): records are returned but NOT committed; the group
        must commit() them, or they are delivered again on the next poll.
        """
        out: list[dict] = []
        for partition in range(self.partitions):
            committed = group.committed_offset(partition)
            for offset, event in self._log[partition]:
                if offset < committed:
                    continue
                if len(out) >= max_records:
                    return out
                key = event["event_id"]
                self._delivery_count[key] = self._delivery_count.get(key, 0) + 1
                out.append({**event, "_partition": partition, "_offset": offset})
        return out

    def commit(self, group: "ConsumerGroup", records: list[dict]) -> None:
        """Advance the group's committed offset past each record. Mirrors commit()."""
        for record in records:
            group.advance(record["_partition"], record["_offset"] + 1)

    def fail(self, group: "ConsumerGroup", record: dict) -> str:
        """Record a failed processing attempt.

        Returns "retry" until the 3rd failed delivery, then moves the event
        to the dead-letter queue and returns "dead_letter". Mirrors a
        Pub/Sub dead-letter policy / Kafka DLQ after max deliveries.
        """
        count = self._delivery_count.get(record["event_id"], 0)
        if count >= MAX_DELIVERIES:
            self.dead_letter.append(record)
            group.advance(record["_partition"], record["_offset"] + 1)
            return "dead_letter"
        return "retry"

    def lag(self, group: "ConsumerGroup") -> dict[int, int]:
        """Uncommitted records per partition — the consumer-lag gauge."""
        return {
            p: len(self._log[p]) - group.committed_offset(p)
            for p in range(self.partitions)
        }

    def total_records(self) -> int:
        return sum(len(v) for v in self._log.values())


class ConsumerGroup:
    """Committed offsets for one consumer group, per partition."""

    def __init__(self, name: str, partitions: int = 6):
        self.name = name
        self._committed: dict[int, int] = {p: 0 for p in range(partitions)}

    def committed_offset(self, partition: int) -> int:
        return self._committed.get(partition, 0)

    def advance(self, partition: int, offset: int) -> None:
        self._committed[partition] = max(self._committed.get(partition, 0), offset)
