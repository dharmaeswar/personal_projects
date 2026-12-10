"""Spark / Flink-style streaming and batch transforms.

Streaming: event-time tumbling windows with a watermark and allowed
lateness, exactly-once dedupe on event id, per-device hourly
aggregates. Batch: a backfill pass that recomputes a day's aggregates
from the warehouse. Both are local simulations of the framework
semantics, not a Spark or Flink run.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .events import TelemetryEvent


@dataclass
class WindowAggregate:
    device_id: str
    window_start: int  # epoch seconds, hour-aligned
    events: int
    bytes_in: int
    bytes_out: int
    errors: int
    drops: int
    max_latency_ms: float
    avg_loss_pct: float
    max_cpu_pct: float


class StreamProcessor:
    """Flink-style streaming job: watermark, windows, dedupe, late data."""

    def __init__(self, window_seconds: int = 3600, allowed_lateness: int = 300):
        self.window_seconds = window_seconds
        self.allowed_lateness = allowed_lateness
        self._seen_ids: set[str] = set()
        self._windows: dict[tuple[str, int], list[TelemetryEvent]] = defaultdict(list)
        self.duplicates = 0
        self.late_dropped = 0
        self.watermark = 0

    def process(self, event: TelemetryEvent) -> str:
        """Return 'accepted', 'duplicate', or 'late'."""
        if event.event_id in self._seen_ids:
            self.duplicates += 1
            return "duplicate"
        self._seen_ids.add(event.event_id)
        self.watermark = max(self.watermark, event.event_time - 60)
        if event.event_time < self.watermark - self.allowed_lateness:
            self.late_dropped += 1
            return "late"
        window = (event.event_time // self.window_seconds) * self.window_seconds
        self._windows[(event.device_id, window)].append(event)
        return "accepted"

    def process_all(self, events: list[TelemetryEvent]) -> dict[str, int]:
        counts = {"accepted": 0, "duplicate": 0, "late": 0}
        for ev in events:
            counts[self.process(ev)] += 1
        return counts

    def aggregates(self) -> list[WindowAggregate]:
        out: list[WindowAggregate] = []
        for (device_id, window), evs in sorted(self._windows.items()):
            out.append(WindowAggregate(
                device_id=device_id,
                window_start=window,
                events=len(evs),
                bytes_in=sum(e.bytes_in for e in evs),
                bytes_out=sum(e.bytes_out for e in evs),
                errors=sum(e.errors for e in evs),
                drops=sum(e.drops for e in evs),
                max_latency_ms=max(e.latency_ms for e in evs),
                avg_loss_pct=round(
                    sum(e.packet_loss_pct for e in evs) / len(evs), 3),
                max_cpu_pct=max(e.cpu_pct for e in evs),
            ))
        return out


def batch_backfill(events: list[TelemetryEvent],
                   day_start: int) -> list[WindowAggregate]:
    """Spark-style batch pass: recompute one day's hourly aggregates."""
    proc = StreamProcessor()
    day = [e for e in events if day_start <= e.event_time < day_start + 86400]
    proc.process_all(day)
    return proc.aggregates()
