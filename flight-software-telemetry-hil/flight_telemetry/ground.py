"""Ground station: ingest frames, validate them, raise alerts, summarise.

The ground station is the consumer of the flight computer's telemetry. It
checks, in order: the frame decodes (CRC valid), the sequence is contiguous
(no gap, no duplicate), and every channel sits inside its mode-independent
limit. Anything it cannot accept is counted, never silently dropped, and
surfaced in the run report.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .frames import CHANNEL_LIMITS, TelemetryFrame


@dataclass
class Alert:
    kind: str       # "crc", "gap", "duplicate", "limit"
    seq: int
    detail: str


@dataclass
class RunReport:
    received: int = 0
    crc_failures: int = 0
    sequence_gaps: int = 0
    duplicates: int = 0
    limit_violations: int = 0
    alerts: list = field(default_factory=list)

    @property
    def accepted(self) -> int:
        return self.received - self.crc_failures

    @property
    def clean(self) -> bool:
        return (self.crc_failures == 0 and self.sequence_gaps == 0
                and self.duplicates == 0 and self.limit_violations == 0)

    def summary(self) -> dict:
        return {
            "received": self.received,
            "accepted": self.accepted,
            "crc_failures": self.crc_failures,
            "sequence_gaps": self.sequence_gaps,
            "duplicates": self.duplicates,
            "limit_violations": self.limit_violations,
            "alerts": len(self.alerts),
            "clean": self.clean,
        }


class GroundStation:
    def __init__(self) -> None:
        self.report = RunReport()
        self._last_seq: int | None = None
        self._seen: set[int] = set()
        self.frames: list[TelemetryFrame] = []

    def ingest(self, raw: bytes) -> TelemetryFrame | None:
        """Ingest one wire frame. Returns the decoded frame, or None if the
        frame failed CRC (counted, alerted, not stored)."""
        self.report.received += 1
        try:
            frame = TelemetryFrame.decode(raw)
        except ValueError as exc:
            self.report.crc_failures += 1
            self.report.alerts.append(Alert("crc", -1, str(exc)))
            return None
        if frame.seq in self._seen:
            self.report.duplicates += 1
            self.report.alerts.append(
                Alert("duplicate", frame.seq, "seq %d seen twice" % frame.seq))
            return None
        if self._last_seq is not None and frame.seq != self._last_seq + 1:
            self.report.sequence_gaps += 1
            self.report.alerts.append(
                Alert("gap", frame.seq,
                      "expected seq %d, got %d" % (self._last_seq + 1, frame.seq)))
        self._seen.add(frame.seq)
        self._last_seq = frame.seq
        self.frames.append(frame)
        for name, (low, high) in CHANNEL_LIMITS.items():
            value = frame.channel(name)
            if not low <= value <= high:
                self.report.limit_violations += 1
                self.report.alerts.append(
                    Alert("limit", frame.seq,
                          "%s=%.2f outside [%.1f, %.1f]" % (name, value, low, high)))
        return frame

    def ingest_many(self, raws) -> RunReport:
        for raw in raws:
            if raw is not None:
                self.ingest(raw)
        return self.report
