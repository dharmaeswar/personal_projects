"""Streaming ingestion: an in-process ordered event queue that mirrors a
Kafka consumer group on a policy-events topic.

Each event carries an offset; the consumer commits offsets only after a
successful process, and malformed events go to a dead-letter queue (DLQ)
instead of stopping the stream. No broker is used — this is a local
simulation of the Kafka semantics (ordered offsets, consumer-group commit,
DLQ), not a real-time run.
"""

from dataclasses import dataclass, field


@dataclass
class PolicyEvent:
    offset: int
    event_type: str  # NEW_BUSINESS | ENDORSEMENT | LAPSE | REINSTATE
    policy_id: str
    payload: dict


@dataclass
class EventQueue:
    """Simulates a single-partition Kafka topic: append-only, offset-ordered."""

    events: list = field(default_factory=list)
    dlq: list = field(default_factory=list)

    def produce(self, event_type, policy_id, payload):
        self.events.append(
            PolicyEvent(
                offset=len(self.events),
                event_type=event_type,
                policy_id=policy_id,
                payload=payload,
            )
        )

    def consume(self, from_offset=0):
        """Yield events in offset order from the last committed offset."""
        for event in self.events:
            if event.offset >= from_offset:
                yield event


VALID_EVENT_TYPES = {"NEW_BUSINESS", "ENDORSEMENT", "LAPSE", "REINSTATE"}


def process_event(event, applied):
    """Apply one event to the in-memory policy state. Returns True if applied,
    False if the event is malformed (caller routes it to the DLQ)."""
    if event.event_type not in VALID_EVENT_TYPES:
        return False
    if not event.policy_id:
        return False
    applied.append(
        {
            "policy_id": event.policy_id,
            "event_type": event.event_type,
            "offset": event.offset,
            **event.payload,
        }
    )
    return True


def run_consumer(queue, from_offset=0):
    """Consume from an offset, commit only after each successful process,
    DLQ malformed events. Returns (applied_rows, committed_offset)."""
    applied = []
    committed = from_offset
    for event in queue.consume(from_offset):
        if process_event(event, applied):
            committed = event.offset + 1
        else:
            queue.dlq.append(event)
            committed = event.offset + 1  # skip poison message, keep moving
    return applied, committed
