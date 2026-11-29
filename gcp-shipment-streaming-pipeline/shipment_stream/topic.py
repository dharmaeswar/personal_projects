"""In-memory model of a Pub/Sub topic with ordering keys and a dead-letter queue.

Mirrors the production semantics the pipeline relies on, without calling any
cloud service:

- ``publish`` appends a message; ``ordering_key`` (the shipment id) keeps all
  scans for one shipment in order, the way Pub/Sub ordering keys do.
- ``pull`` hands messages out with an ack id; ``ack`` confirms them.
- ``nack`` returns a message for redelivery. After ``max_attempts``
  deliveries the message is moved to the dead-letter topic instead of being
  retried forever.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

MAX_ATTEMPTS = 3


@dataclass
class Message:
    data: dict
    ordering_key: str
    ack_id: str
    delivery_attempts: int = 0


class InMemoryTopic:
    """A FIFO topic with per-message ack/nack and a dead-letter queue."""

    def __init__(self, name: str):
        self.name = name
        self._queue: list[Message] = []
        self._inflight: dict[str, Message] = {}
        self._dlq: list[Message] = []
        self._counter = itertools.count(1)

    def publish(self, data: dict, ordering_key: str) -> str:
        ack_id = f"{self.name}-ack-{next(self._counter)}"
        self._queue.append(
            Message(data=data, ordering_key=ordering_key, ack_id=ack_id)
        )
        return ack_id

    def pull(self, max_messages: int = 10) -> list[Message]:
        """Hand out up to ``max_messages`` messages, in publish order."""
        out: list[Message] = []
        while self._queue and len(out) < max_messages:
            msg = self._queue.pop(0)
            msg.delivery_attempts += 1
            self._inflight[msg.ack_id] = msg
            out.append(msg)
        return out

    def ack(self, ack_id: str) -> bool:
        return self._inflight.pop(ack_id, None) is not None

    def nack(self, ack_id: str) -> bool:
        """Return a message for redelivery, or dead-letter it if exhausted."""
        msg = self._inflight.pop(ack_id, None)
        if msg is None:
            return False
        if msg.delivery_attempts >= MAX_ATTEMPTS:
            self._dlq.append(msg)
        else:
            self._queue.append(msg)
        return True

    @property
    def dlq(self) -> list[Message]:
        return list(self._dlq)

    @property
    def pending(self) -> int:
        return len(self._queue) + len(self._inflight)

    def __len__(self) -> int:
        return len(self._queue)
