"""Event ingest with validation, quarantine, and quality thresholds.

Raw audience events arrive as dicts::

    {
        "ts": "2026-11-20T14:03:11Z",
        "identifiers": {"device_id": "tv-123", "cookie_id": "c-9"},
        "channel": "ctv",                # where the event happened
        "event_type": "impression",      # impression | click | conversion
    }

Bad rows are never dropped silently: they go to a quarantine list with
the exact reason they failed, and the ingest report counts them. If the
quarantine rate crosses a configurable threshold the report flags the
batch — the same "validate before you trust the pipeline" pattern used
for model-input pipelines: a bad upstream feed should page a human, not
quietly shrink the audience.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Tuple

from .graph import IDENTIFIER_TYPES

EVENT_TYPES = ("impression", "click", "conversion", "pageview")
CHANNELS = ("ctv", "mobile", "desktop", "tablet", "dooh")


@dataclass
class QuarantinedEvent:
    event: dict
    reason: str


@dataclass
class IngestReport:
    accepted: List[dict] = field(default_factory=list)
    quarantined: List[QuarantinedEvent] = field(default_factory=list)
    quarantine_threshold: float = 0.05

    @property
    def total(self) -> int:
        return len(self.accepted) + len(self.quarantined)

    @property
    def quarantine_rate(self) -> float:
        return len(self.quarantined) / self.total if self.total else 0.0

    @property
    def threshold_breached(self) -> bool:
        return self.quarantine_rate > self.quarantine_threshold

    def summary(self) -> Dict[str, object]:
        return {
            "total": self.total,
            "accepted": len(self.accepted),
            "quarantined": len(self.quarantined),
            "quarantine_rate": round(self.quarantine_rate, 4),
            "quarantine_threshold": self.quarantine_threshold,
            "threshold_breached": self.threshold_breached,
        }


def _parse_ts(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing or invalid 'ts'")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"unparseable 'ts': {value!r}") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def validate_event(event: object) -> Tuple[dict, datetime]:
    """Validate one raw event; return (normalised event, parsed ts).

    Raises ValueError with a precise reason for every rejected shape.
    """
    if not isinstance(event, dict):
        raise ValueError("event is not an object")
    ts = _parse_ts(event.get("ts"))
    identifiers = event.get("identifiers")
    if not isinstance(identifiers, dict) or not identifiers:
        raise ValueError("missing or empty 'identifiers'")
    for id_type, value in identifiers.items():
        if id_type not in IDENTIFIER_TYPES:
            raise ValueError(f"unknown identifier type: {id_type!r}")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"empty value for identifier {id_type!r}")
    channel = event.get("channel")
    if channel not in CHANNELS:
        raise ValueError(f"unknown channel: {channel!r}")
    event_type = event.get("event_type")
    if event_type not in EVENT_TYPES:
        raise ValueError(f"unknown event_type: {event_type!r}")
    normalised = {
        "ts": event["ts"],
        "identifiers": dict(identifiers),
        "channel": channel,
        "event_type": event_type,
    }
    return normalised, ts


def ingest(events: List[dict], quarantine_threshold: float = 0.05) -> IngestReport:
    """Validate a batch of events, splitting accepted vs quarantined."""
    report = IngestReport(quarantine_threshold=quarantine_threshold)
    for event in events:
        try:
            normalised, _ = validate_event(event)
        except ValueError as exc:
            report.quarantined.append(
                QuarantinedEvent(event=event if isinstance(event, dict) else {}, reason=str(exc))
            )
        else:
            report.accepted.append(normalised)
    return report
