"""Event bus with Kafka / Azure Service Bus semantics.

Topics carry domain events (claim.submitted, remittance.posted, ...).
Delivery is at-least-once: a handler that raises is retried up to
``max_retries`` times and then the event lands in the dead-letter queue
with the failure reason, exactly like a Service Bus DLQ. Every event
carries an idempotency key; the dispatcher records a key after a
successful handler run and skips keys already seen, so a duplicate
delivery is a no-op and processing is effectively-once.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field


@dataclass
class Event:
    topic: str
    payload: dict
    idempotency_key: str
    event_id: str = ""
    attempts: int = 0


@dataclass
class DeadLetter:
    event: Event
    reason: str
    failed_at: float = field(default_factory=time.time)


class EventBus:
    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
        self._handlers: dict[str, list] = {}
        self._seen_keys: set[str] = set()
        self.dead_letter_queue: list[DeadLetter] = []
        self.published: list[Event] = []
        self._counter = itertools.count(1)

    def subscribe(self, topic: str, handler) -> None:
        self._handlers.setdefault(topic, []).append(handler)

    def publish(self, topic: str, payload: dict, idempotency_key: str) -> Event:
        event = Event(
            topic=topic,
            payload=payload,
            idempotency_key=idempotency_key,
            event_id=f"evt-{next(self._counter):06d}",
        )
        self.published.append(event)
        self._dispatch(event)
        return event

    def _dispatch(self, event: Event) -> None:
        if event.idempotency_key in self._seen_keys:
            return  # duplicate delivery: already processed, skip
        handlers = self._handlers.get(event.topic, [])
        if not handlers:
            return
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            event.attempts = attempt + 1
            try:
                for handler in handlers:
                    handler(event)
            except Exception as exc:  # noqa: BLE001 - retry then dead-letter
                last_error = exc
                continue
            self._seen_keys.add(event.idempotency_key)
            return
        self.dead_letter_queue.append(
            DeadLetter(event=event, reason=f"handler failed after {self.max_retries} retries: {last_error}")
        )

    def redrive(self, dead_letter: DeadLetter) -> None:
        """Re-queue a dead-lettered event for one more delivery attempt."""
        self.dead_letter_queue.remove(dead_letter)
        self._dispatch(dead_letter.event)
