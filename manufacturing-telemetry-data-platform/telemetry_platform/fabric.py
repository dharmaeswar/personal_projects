"""Plant event-fabric model: subjects, durable consumers, edge replay.

Synthetic, in-memory model of a NATS/JetStream-style fabric for plant
machine/controller data. No real NATS server, PLC, or plant is called.
"""
from __future__ import annotations

from dataclasses import dataclass, field


def subject_matches(pattern: str, subject: str) -> bool:
    """NATS-style wildcards: * = one token, > = one or more trailing."""
    p, s = pattern.split("."), subject.split(".")
    for i, tok in enumerate(p):
        if tok == ">":
            return len(s) > i
        if i >= len(s) or (tok != "*" and tok != s[i]):
            return False
    return len(p) == len(s)


@dataclass
class Message:
    seq: int
    subject: str
    payload: dict
    ts: float


@dataclass
class Consumer:
    name: str
    pattern: str
    acked: set = field(default_factory=set)
    delivered: dict = field(default_factory=dict)  # seq -> delivery count


class Fabric:
    """Append-only stream with retention, durable consumers, audit."""

    def __init__(self, max_messages: int = 10000, allowed_publishers=None):
        self.max_messages = max_messages
        self.allowed = set(allowed_publishers or [])
        self.messages: list[Message] = []
        self.consumers: dict[str, Consumer] = {}
        self.audit: list[dict] = []
        self._seq = 0
        self.latest_state: dict[str, dict] = {}

    def publish(self, subject: str, payload: dict, ts: float,
                publisher: str = "edge") -> Message:
        if self.allowed and publisher not in self.allowed:
            self.audit.append({"event": "publish_denied", "subject": subject,
                               "publisher": publisher, "ts": ts})
            raise PermissionError(f"publisher {publisher} not authorized")
        if not isinstance(payload, dict) or "machine_id" not in payload:
            raise ValueError("payload must be a dict with machine_id")
        self._seq += 1
        msg = Message(self._seq, subject, dict(payload), ts)
        self.messages.append(msg)
        self.latest_state[payload["machine_id"]] = {**payload, "ts": ts,
                                                    "subject": subject}
        while len(self.messages) > self.max_messages:
            self.messages.pop(0)  # retention: oldest expires first
        self.audit.append({"event": "publish", "subject": subject,
                           "seq": msg.seq, "publisher": publisher, "ts": ts})
        return msg

    def add_consumer(self, name: str, pattern: str) -> Consumer:
        c = Consumer(name, pattern)
        self.consumers[name] = c
        return c

    def fetch(self, name: str, limit: int = 100) -> list[Message]:
        c = self.consumers[name]
        out = []
        for m in self.messages:
            if m.seq in c.acked or not subject_matches(c.pattern, m.subject):
                continue
            c.delivered[m.seq] = c.delivered.get(m.seq, 0) + 1
            out.append(m)
            if len(out) >= limit:
                break
        return out

    def ack(self, name: str, seq: int) -> None:
        self.consumers[name].acked.add(seq)

    def lag(self, name: str) -> int:
        c = self.consumers[name]
        return sum(1 for m in self.messages
                   if m.seq not in c.acked
                   and subject_matches(c.pattern, m.subject))

    def redeliveries(self, name: str) -> int:
        return sum(n - 1 for n in self.consumers[name].delivered.values()
                   if n > 1)

    def query_state(self, machine_id: str):
        """Request/reply: current equipment state on demand."""
        return self.latest_state.get(machine_id)

    def metrics(self, now: float) -> dict:
        fresh = [now - m.ts for m in self.messages]
        return {
            "messages": len(self.messages),
            "consumers": {n: self.lag(n) for n in self.consumers},
            "max_age_s": max(fresh) if fresh else 0.0,
            "audit_events": len(self.audit),
        }


class EdgeBuffer:
    """Store-and-forward at the plant edge when the network drops."""

    def __init__(self, capacity: int = 1000):
        self.capacity = capacity
        self.queue: list[tuple] = []
        self.dropped = 0

    def send(self, fabric: Fabric, subject, payload, ts, online: bool):
        if online:
            self.flush(fabric)
            return fabric.publish(subject, payload, ts)
        if len(self.queue) >= self.capacity:
            self.dropped += 1
            return None
        self.queue.append((subject, payload, ts))
        return None

    def flush(self, fabric: Fabric) -> int:
        n = 0
        while self.queue:
            subject, payload, ts = self.queue.pop(0)
            fabric.publish(subject, payload, ts)
            n += 1
        return n
