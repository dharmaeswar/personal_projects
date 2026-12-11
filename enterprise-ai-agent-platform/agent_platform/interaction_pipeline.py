"""Event-driven enterprise interaction pipeline (added Dec 11, 2026).

Backend platform component of the kind an enterprise AI platform team
builds: interaction events (calls, chats, tickets) arrive on a queue,
are validated and de-duplicated, enriched through an ML model API seam,
and stored with a full status timeline so failures can be debugged end
to end. All data is synthetic; the model client is deterministic and
offline, and a real model API plugs into the same ``ModelClient`` seam.
"""
from __future__ import annotations

import hashlib
from collections import deque
from dataclasses import dataclass, field

CHANNELS = ("voice", "chat", "email", "ticket")
MAX_ATTEMPTS = 3


class ValidationError(ValueError):
    """Raised when an interaction event fails validation."""


@dataclass
class InteractionEvent:
    event_id: str
    tenant: str
    channel: str
    text: str
    idempotency_key: str = ""


@dataclass
class ProcessedInteraction:
    event_id: str
    tenant: str
    channel: str
    status: str  # queued -> processing -> enriched | dead_letter
    sentiment: str = ""
    topics: list = field(default_factory=list)
    attempts: int = 0
    timeline: list = field(default_factory=list)
    error: str = ""


class DeterministicModelClient:
    """Offline stand-in for an ML model API (sentiment + topic tagging)."""

    POSITIVE = ("thank", "great", "resolved", "happy", "excellent")
    NEGATIVE = ("angry", "broken", "refund", "cancel", "terrible")
    TOPICS = {
        "billing": ("bill", "charge", "invoice", "payment"),
        "support": ("help", "error", "broken", "issue"),
        "sales": ("price", "quote", "upgrade", "plan"),
    }

    def __init__(self, fail_first_n: int = 0) -> None:
        self._fail_first_n = fail_first_n
        self.calls = 0

    def enrich(self, text: str) -> dict:
        self.calls += 1
        if self.calls <= self._fail_first_n:
            raise ConnectionError("model API temporarily unavailable")
        low = text.lower()
        score = sum(w in low for w in self.POSITIVE) - sum(
            w in low for w in self.NEGATIVE)
        sentiment = "positive" if score > 0 else "negative" if score < 0 else "neutral"
        topics = [name for name, words in self.TOPICS.items()
                  if any(w in low for w in words)]
        return {"sentiment": sentiment, "topics": topics}


class InteractionPipeline:
    """Queue-backed pipeline: validate -> dedupe -> enrich -> store."""

    def __init__(self, model_client=None) -> None:
        self._queue: deque = deque()
        self._store: dict = {}
        self._seen_keys: dict = {}
        self._dead_letter: list = []
        self.model = model_client or DeterministicModelClient()
        self.metrics = {"submitted": 0, "duplicates": 0,
                        "enriched": 0, "dead_lettered": 0, "retries": 0}

    @staticmethod
    def validate(event: InteractionEvent) -> None:
        if not event.event_id.strip():
            raise ValidationError("event_id is required")
        if not event.tenant.strip():
            raise ValidationError("tenant is required")
        if event.channel not in CHANNELS:
            raise ValidationError(f"channel must be one of {CHANNELS}")
        if not event.text.strip():
            raise ValidationError("text is required")

    def submit(self, event: InteractionEvent) -> ProcessedInteraction:
        """Validate and enqueue; idempotency-key retries return the original."""
        self.validate(event)
        key = event.idempotency_key or hashlib.sha256(
            f"{event.tenant}:{event.event_id}".encode()).hexdigest()
        if key in self._seen_keys:
            self.metrics["duplicates"] += 1
            return self._store[self._seen_keys[key]]
        record = ProcessedInteraction(
            event_id=event.event_id, tenant=event.tenant,
            channel=event.channel, status="queued", timeline=["queued"])
        self._store[event.event_id] = record
        self._seen_keys[key] = event.event_id
        self._queue.append((event, record))
        self.metrics["submitted"] += 1
        return record

    def process_next(self) -> ProcessedInteraction | None:
        """Process one queued event, retrying transient model API failures."""
        if not self._queue:
            return None
        event, record = self._queue.popleft()
        record.status = "processing"
        record.timeline.append("processing")
        while record.attempts < MAX_ATTEMPTS:
            record.attempts += 1
            try:
                result = self.model.enrich(event.text)
            except ConnectionError as exc:
                record.error = str(exc)
                if record.attempts < MAX_ATTEMPTS:
                    self.metrics["retries"] += 1
                    record.timeline.append(f"retry_{record.attempts}")
                    continue
                record.status = "dead_letter"
                record.timeline.append("dead_letter")
                self._dead_letter.append(record)
                self.metrics["dead_lettered"] += 1
                return record
            record.sentiment = result["sentiment"]
            record.topics = result["topics"]
            record.status = "enriched"
            record.error = ""
            record.timeline.append("enriched")
            self.metrics["enriched"] += 1
            return record
        return record

    def drain(self) -> list:
        out = []
        while self._queue:
            out.append(self.process_next())
        return out

    def get(self, event_id: str) -> ProcessedInteraction | None:
        return self._store.get(event_id)

    def dead_letters(self) -> list:
        return list(self._dead_letter)

    def pending(self) -> int:
        return len(self._queue)
