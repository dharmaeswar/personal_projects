"""Comms Data Platform — production streaming pipelines for delivery events.

Added for the Carvana Senior Data Engineer (Nurture team) role: the
Nurture communication platform moves delivery events (sent, delivered,
opened, clicked, bounced, failed) for email, SMS and push through event
streams into tables downstream teams consume. This module is the local,
stdlib-only model of that streaming path. Each function names the real
streaming operation it mirrors (Kafka consumer, Flink/Spark Structured
Streaming window, exactly-once dedup, dead-letter queue, checkpoint).

All events here are synthetic. No real Carvana, customer, or campaign
data is used, and nothing here ran in production.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

CHANNELS = ("email", "sms", "push")
EVENT_TYPES = ("sent", "delivered", "opened", "clicked", "bounced", "failed")


@dataclass(frozen=True)
class DeliveryEvent:
    """One delivery event on the stream (Kafka record equivalent)."""

    event_id: str
    message_id: str
    campaign_id: str
    channel: str
    event_type: str
    event_ts: int  # epoch seconds
    user_id: str


@dataclass
class EventStream:
    """An append-only topic with partitions and per-group offsets.

    Mirrors a Kafka topic: producers append, consumers read by offset,
    and each consumer group tracks its own committed offset so a restart
    resumes where it left off instead of reprocessing the whole topic.
    """

    partitions: int = 3
    _records: list = field(default_factory=list)
    _offsets: dict = field(default_factory=dict)

    def produce(self, event: DeliveryEvent) -> int:
        """Append an event; returns its offset. Partition = hash of key."""
        partition = abs(hash(event.message_id)) % self.partitions
        offset = len(self._records)
        self._records.append(
            {"offset": offset, "partition": partition, "event": event}
        )
        return offset

    def consume(self, group: str, max_records: int = 100) -> list[DeliveryEvent]:
        """Read up to max_records after the group's committed offset."""
        start = self._offsets.get(group, 0)
        batch = self._records[start : start + max_records]
        return [r["event"] for r in batch]

    def commit(self, group: str, count: int) -> int:
        """Advance the group's committed offset by count records."""
        self._offsets[group] = self._offsets.get(group, 0) + count
        return self._offsets[group]

    def lag(self, group: str) -> int:
        """Unconsumed records for the group (consumer-lag equivalent)."""
        return len(self._records) - self._offsets.get(group, 0)


def _poison_reason(event: DeliveryEvent) -> str | None:
    if not event.event_id or not event.message_id or not event.campaign_id:
        return "missing_id"
    if event.channel not in CHANNELS:
        return "unknown_channel"
    if event.event_type not in EVENT_TYPES:
        return "unknown_event_type"
    if event.event_ts < 0:
        return "negative_timestamp"
    return None


def process_batch(events, watermark_ts: int | None = None, seen_ids=None):
    """Process one micro-batch the way a streaming job does.

    Steps, in order: validate (poison rows to the DLQ with a reason),
    dedup by event_id (exactly-once: a re-delivered event is dropped,
    never double-counted), route late events (event_ts behind the
    watermark) to a late table instead of the windowed aggregates, then
    aggregate the on-time events into hourly windows per campaign and
    channel. Returns a summary dict with counts, the DLQ, the late
    events, and the windowed aggregates.
    """
    seen = set() if seen_ids is None else seen_ids
    dlq: list[dict] = []
    late: list[DeliveryEvent] = []
    windows: dict[tuple, dict] = defaultdict(
        lambda: {t: 0 for t in EVENT_TYPES}
    )
    accepted = duplicates = 0
    for event in events:
        reason = _poison_reason(event)
        if reason is not None:
            dlq.append({"event": event, "reason": reason})
            continue
        if event.event_id in seen:
            duplicates += 1
            continue
        seen.add(event.event_id)
        if watermark_ts is not None and event.event_ts < watermark_ts:
            late.append(event)
            continue
        accepted += 1
        hour = (event.event_ts // 3600) * 3600
        key = (event.campaign_id, event.channel, hour)
        windows[key][event.event_type] += 1
    aggregates = [
        {
            "campaign_id": campaign,
            "channel": channel,
            "window_start_ts": hour,
            "counts": dict(counts),
            "total": sum(counts.values()),
        }
        for (campaign, channel, hour), counts in sorted(windows.items())
    ]
    return {
        "accepted": accepted,
        "duplicates_dropped": duplicates,
        "dlq": dlq,
        "late": late,
        "aggregates": aggregates,
    }


class Checkpoint:
    """Durable streaming checkpoint (offset + dedup set), JSON on disk.

    Mirrors a Flink/Spark checkpoint: after every micro-batch the job
    writes where it stopped, so a restart resumes without reprocessing
    or double-counting.
    """

    def __init__(self, path):
        self.path = Path(path)

    def save(self, offset: int, seen_ids) -> None:
        payload = {"offset": offset, "seen_ids": sorted(seen_ids)}
        self.path.write_text(json.dumps(payload, indent=2))

    def load(self):
        if not self.path.exists():
            return {"offset": 0, "seen_ids": set()}
        payload = json.loads(self.path.read_text())
        return {
            "offset": int(payload["offset"]),
            "seen_ids": set(payload["seen_ids"]),
        }
