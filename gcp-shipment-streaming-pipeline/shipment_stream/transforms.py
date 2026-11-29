"""Beam-style transforms: dedupe, normalize, watermark, windowed aggregation.

Each function mirrors one Dataflow (Apache Beam) step in the production
pipeline, written in plain Python so it runs locally with no GCP service:

- ``dedupe`` — keep the first copy of each ``event_id`` (producer retries).
- ``normalize`` — canonicalize hub codes and scan types; bad rows go to a
  quarantine list with a reason, never dropped silently.
- ``WatermarkTracker`` — event-time watermark with allowed lateness; events
  older than ``watermark - allowed_lateness`` are late and quarantined.
- ``window_aggregate`` — tumbling-window counts per hub, the shape of the
  hourly hub-throughput table the pipeline materializes in BigQuery.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta

from .events import KNOWN_HUBS, SCAN_TYPES, ScanEvent


def dedupe(events: list[ScanEvent]) -> tuple[list[ScanEvent], list[ScanEvent]]:
    """Split events into (unique, duplicates) by ``event_id``, keeping first."""
    seen: set[str] = set()
    unique: list[ScanEvent] = []
    duplicates: list[ScanEvent] = []
    for ev in events:
        if ev.event_id in seen:
            duplicates.append(ev)
        else:
            seen.add(ev.event_id)
            unique.append(ev)
    return unique, duplicates


def normalize(events: list[ScanEvent]) -> tuple[list[ScanEvent], list[tuple[ScanEvent, str]]]:
    """Canonicalize codes; return (clean, [(event, reason), ...] quarantined)."""
    clean: list[ScanEvent] = []
    quarantined: list[tuple[ScanEvent, str]] = []
    for ev in events:
        hub = ev.hub_code.strip().upper()
        scan = ev.scan_type.strip().lower()
        if hub not in KNOWN_HUBS:
            quarantined.append((ev, f"unknown hub_code after normalize: {hub!r}"))
            continue
        if scan not in SCAN_TYPES:
            quarantined.append((ev, f"unknown scan_type after normalize: {scan!r}"))
            continue
        clean.append(
            ScanEvent(
                event_id=ev.event_id,
                shipment_id=ev.shipment_id.strip(),
                hub_code=hub,
                scan_type=scan,
                event_ts=ev.event_ts,
                weight_kg=ev.weight_kg,
                source_system=ev.source_system,
                extras=ev.extras,
            )
        )
    return clean, quarantined


class WatermarkTracker:
    """Event-time watermark: max event time seen minus allowed lateness."""

    def __init__(self, allowed_lateness: timedelta = timedelta(minutes=10)):
        self.allowed_lateness = allowed_lateness
        self.max_seen: datetime | None = None

    def observe(self, event_ts: datetime) -> None:
        if self.max_seen is None or event_ts > self.max_seen:
            self.max_seen = event_ts

    @property
    def watermark(self) -> datetime | None:
        if self.max_seen is None:
            return None
        return self.max_seen - self.allowed_lateness

    def is_late(self, event_ts: datetime) -> bool:
        wm = self.watermark
        return wm is not None and event_ts < wm


def window_aggregate(
    events: list[ScanEvent], window_minutes: int = 60
) -> dict[tuple[str, datetime, str], int]:
    """Tumbling-window scan counts keyed by (hub, window_start, scan_type)."""
    counts: Counter = Counter()
    for ev in events:
        start = ev.event_ts.replace(
            minute=(ev.event_ts.minute // window_minutes) * window_minutes,
            second=0,
            microsecond=0,
        )
        counts[(ev.hub_code, start, ev.scan_type)] += 1
    return dict(counts)


def hub_throughput(counts: dict[tuple[str, datetime, str], int]) -> dict[str, int]:
    """Total scans per hub across all windows and scan types."""
    totals: dict[str, int] = defaultdict(int)
    for (hub, _start, _scan), n in counts.items():
        totals[hub] += n
    return dict(totals)
