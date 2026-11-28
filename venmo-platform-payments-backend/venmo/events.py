"""Event bus in the shape of Kafka: append-only topics, partition keys,
consumer offsets, and a dead-letter queue for failed deliveries.

In-process only: no broker, no network. A consumer handler that raises
sends the record to the DLQ instead of losing it.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

PARTITIONS = 8


@dataclass
class Event:
    topic: str
    partition: int
    offset: int
    key: str
    payload: dict


@dataclass
class DeadLetter:
    topic: str
    key: str
    payload: dict
    error: str


class EventBus:
    def __init__(self) -> None:
        self._topics: dict[str, list[Event]] = {}
        self._offsets: dict[tuple[str, str], int] = {}
        self.dead_letter: list[DeadLetter] = []

    @staticmethod
    def partition_for(key: str) -> int:
        digest = hashlib.sha256(key.encode()).hexdigest()
        return int(digest, 16) % PARTITIONS

    def publish(self, topic: str, key: str, payload: dict) -> Event:
        log = self._topics.setdefault(topic, [])
        event = Event(topic=topic, partition=self.partition_for(key),
                      offset=len(log), key=key, payload=dict(payload))
        log.append(event)
        return event

    def consume(self, topic: str, group: str, handler) -> int:
        """Deliver every event after the group's committed offset.
        Returns the number of events delivered successfully. A handler
        failure moves that event to the DLQ and advances past it."""
        log = self._topics.get(topic, [])
        start = self._offsets.get((topic, group), 0)
        delivered = 0
        for event in log[start:]:
            try:
                handler(event)
            except Exception as exc:  # noqa: BLE001 - delivery must not stop
                self.dead_letter.append(DeadLetter(
                    topic=topic, key=event.key, payload=event.payload,
                    error=str(exc)))
            else:
                delivered += 1
            self._offsets[(topic, group)] = event.offset + 1
        return delivered

    def topic_size(self, topic: str) -> int:
        return len(self._topics.get(topic, []))
