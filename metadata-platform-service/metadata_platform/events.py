"""Metadata event log: streaming change events with safe redelivery.

Producers (file uploads, extract jobs, governance actions) publish
metadata change events. Delivery is at-least-once, as with Kafka/PubSub:
the same event can arrive twice, so the log deduplicates on event id and
a replay applies each event exactly once. Events for one entity are
ordered by sequence. Malformed events (unknown kind, non-dict payload)
never enter the log; they go to a dead-letter list with the reason, so
on-call can see them instead of losing them silently.
"""
from __future__ import annotations

from dataclasses import dataclass

KNOWN_KINDS = {
    "template_created",
    "instance_applied",
    "instance_updated",
    "instance_removed",
    "lineage_added",
}


@dataclass(frozen=True)
class MetadataEvent:
    event_id: str
    entity_key: str
    kind: str
    payload: dict
    seq: int


@dataclass
class DeadLetter:
    event_id: str
    entity_key: str
    kind: str
    reason: str


class MetadataEventLog:
    def __init__(self):
        self._events = []
        self._seen_ids = set()
        self._dead_letters = []
        self._seq = 0

    def append(self, event_id, entity_key, kind, payload):
        """Append an event. Returns True, or False if it is a duplicate.

        Raises ValueError for a malformed event (also dead-lettered).
        """
        if kind not in KNOWN_KINDS:
            reason = f"unknown event kind {kind!r}"
            self._dead_letters.append(
                DeadLetter(event_id, entity_key, kind, reason)
            )
            raise ValueError(reason)
        if not isinstance(payload, dict):
            reason = "payload must be a dict"
            self._dead_letters.append(
                DeadLetter(event_id, entity_key, kind, reason)
            )
            raise ValueError(reason)
        if event_id in self._seen_ids:
            return False
        self._seq += 1
        self._seen_ids.add(event_id)
        self._events.append(
            MetadataEvent(event_id, entity_key, kind, dict(payload), self._seq)
        )
        return True

    def events_for(self, entity_key):
        return [e for e in self._events if e.entity_key == entity_key]

    def all_events(self):
        return list(self._events)

    def dead_letters(self):
        return list(self._dead_letters)

    def replay(self, handler):
        """Apply every event once, in order. Returns (applied, failed)."""
        applied, failed = 0, 0
        for event in self._events:
            try:
                if handler(event):
                    applied += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
        return applied, failed
