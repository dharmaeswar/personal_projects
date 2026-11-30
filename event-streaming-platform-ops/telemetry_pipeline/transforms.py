"""Spark-style batch and streaming transforms for telemetry.

The transform stage mirrors the pattern of a Spark Structured
Streaming / batch job over the ingested readings: dedupe by event
id (so at-least-once redelivery is safe), turn monotonic counters
into per-second rates, aggregate into hourly tumbling windows per
device/interface, and flag late data against a watermark instead of
dropping it. The code runs on plain Python lists — it models the
transform logic, not a real Spark or Flink cluster — and Flink is
named only as the pattern being modeled, not as production
experience.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .events import COUNTER_FIELDS, TelemetryReading

WINDOW_SECONDS = 3600  # hourly tumbling windows


@dataclass
class WindowAggregate:
    """One hour of telemetry for one device/interface."""

    device_id: str
    interface: str
    window_start: int
    readings: int = 0
    bytes_in_rate: float = 0.0  # bytes per second, averaged
    bytes_out_rate: float = 0.0
    total_errors: int = 0
    total_drops: int = 0
    max_cpu_pct: float = 0.0
    counter_resets: int = 0


@dataclass
class TransformResult:
    clean: list[TelemetryReading] = field(default_factory=list)
    duplicates: int = 0
    late: list[TelemetryReading] = field(default_factory=list)
    windows: list[WindowAggregate] = field(default_factory=list)


def dedupe(readings: list[TelemetryReading]) -> tuple[list[TelemetryReading], int]:
    """Drop repeat event ids, keeping the first copy seen."""
    seen: set[str] = set()
    out: list[TelemetryReading] = []
    duplicates = 0
    for reading in readings:
        if reading.event_id in seen:
            duplicates += 1
            continue
        seen.add(reading.event_id)
        out.append(reading)
    return out, duplicates


def apply_watermark(readings: list[TelemetryReading],
                    watermark_seconds: int = 600
                    ) -> tuple[list[TelemetryReading], list[TelemetryReading]]:
    """Split readings into on-time and late against a watermark.

    The watermark is the newest event time seen minus the allowed
    lateness. Late readings stay in the result (flagged) so they can
    be counted and backfilled, never dropped silently.
    """
    if not readings:
        return [], []
    newest = max(r.event_time for r in readings)
    cutoff = newest - watermark_seconds
    on_time = [r for r in readings if r.event_time >= cutoff]
    late = [r for r in readings if r.event_time < cutoff]
    return on_time, late


def counter_rates(readings: list[TelemetryReading]) -> dict[str, float]:
    """Per-second rates from successive counter readings.

    Readings are grouped by device/interface and sorted by event
    time; a counter that falls (device reboot / reset) is counted as
    a reset and skipped instead of producing a negative rate.
    Returns the mean rate per counter field plus a reset count.
    """
    grouped: dict[tuple[str, str], list[TelemetryReading]] = {}
    for reading in readings:
        grouped.setdefault((reading.device_id, reading.interface),
                           []).append(reading)
    totals: dict[str, float] = {f: 0.0 for f in COUNTER_FIELDS}
    spans: dict[str, float] = {f: 0.0 for f in COUNTER_FIELDS}
    resets = 0
    for rows in grouped.values():
        rows.sort(key=lambda r: r.event_time)
        for prev, cur in zip(rows, rows[1:]):
            span = cur.event_time - prev.event_time
            if span <= 0:
                continue
            for f in COUNTER_FIELDS:
                delta = getattr(cur, f) - getattr(prev, f)
                if delta < 0:
                    resets += 1
                    continue
                totals[f] += delta
                spans[f] += span
    rates = {f: (totals[f] / spans[f] if spans[f] else 0.0)
             for f in COUNTER_FIELDS}
    rates["counter_resets"] = float(resets)
    return rates


def counter_deltas(rows: list[TelemetryReading], field: str) -> int:
    """Sum of positive counter deltas across successive readings.

    A falling counter is a device reset, not negative errors, so it
    contributes 0 here; resets are counted separately.
    """
    total = 0
    for prev, cur in zip(rows, rows[1:]):
        delta = getattr(cur, field) - getattr(prev, field)
        if delta > 0:
            total += delta
    return total


def tumbling_windows(readings: list[TelemetryReading]) -> list[WindowAggregate]:
    """Aggregate readings into hourly tumbling windows per device/interface."""
    grouped: dict[tuple[str, str, int], list[TelemetryReading]] = {}
    for reading in readings:
        window_start = (reading.event_time // WINDOW_SECONDS) * WINDOW_SECONDS
        grouped.setdefault((reading.device_id, reading.interface,
                            window_start), []).append(reading)
    windows: list[WindowAggregate] = []
    for (device, interface, start), rows in sorted(grouped.items()):
        rows.sort(key=lambda r: r.event_time)
        rates = counter_rates(rows)
        resets = 0
        for prev, cur in zip(rows, rows[1:]):
            if cur.bytes_in < prev.bytes_in:
                resets += 1
        windows.append(WindowAggregate(
            device_id=device, interface=interface, window_start=start,
            readings=len(rows),
            bytes_in_rate=round(rates["bytes_in"], 2),
            bytes_out_rate=round(rates["bytes_out"], 2),
            total_errors=counter_deltas(rows, "errors_in"),
            total_drops=counter_deltas(rows, "drops_out"),
            max_cpu_pct=max(r.cpu_pct for r in rows),
            counter_resets=resets,
        ))
    return windows


def transform(readings: list[TelemetryReading],
              watermark_seconds: int = 600) -> TransformResult:
    """Full transform: dedupe, watermark split, windowed aggregates."""
    clean, duplicates = dedupe(readings)
    on_time, late = apply_watermark(clean, watermark_seconds)
    return TransformResult(clean=on_time, duplicates=duplicates,
                           late=late,
                           windows=tumbling_windows(on_time))
