"""Shipment scan events: model, validation, and synthetic generation.

A parcel shipment scan is the atomic fact this pipeline carries: one scan of
one shipment at one hub at one time. The event model mirrors the Pub/Sub
message schema the production pipeline would publish, and the validation
rules mirror the Great Expectations checks run downstream.

All data is synthetic and seeded. No real FedEx shipment, hub, or customer
data is used, and nothing here describes a real company's traffic or a
production pipeline.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

SCAN_TYPES = (
    "pickup",
    "depart",
    "arrive",
    "out_for_delivery",
    "delivered",
    "exception",
)

# Hub codes used by the synthetic generator. MEM / DFW / PIT are the three
# domiciles named in the FedEx Data Engineer III posting (Memphis, the Plano
# area, Pittsburgh); the rest are ordinary network hubs.
KNOWN_HUBS = ("MEM", "DFW", "PIT", "IND", "OAK", "EWR", "AFW", "LAX")

REQUIRED_FIELDS = ("event_id", "shipment_id", "hub_code", "scan_type", "event_ts")


@dataclass(frozen=True)
class ScanEvent:
    """One shipment scan, as published to the Pub/Sub topic."""

    event_id: str
    shipment_id: str
    hub_code: str
    scan_type: str
    event_ts: datetime
    weight_kg: float | None = None
    source_system: str = "hub-scanner"
    # Extra fields a producer may add later (schema evolution): carried
    # through, never dropped, never required.
    extras: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = {
            "event_id": self.event_id,
            "shipment_id": self.shipment_id,
            "hub_code": self.hub_code,
            "scan_type": self.scan_type,
            "event_ts": self.event_ts.isoformat(),
            "weight_kg": self.weight_kg,
            "source_system": self.source_system,
        }
        d.update(self.extras)
        return d


def validate_event(raw: dict) -> list[str]:
    """Return a list of validation errors; empty means the event is valid."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return ["event is not an object"]
    for f in REQUIRED_FIELDS:
        if raw.get(f) in (None, ""):
            errors.append(f"missing required field: {f}")
    if raw.get("scan_type") not in (None, "") and raw["scan_type"] not in SCAN_TYPES:
        errors.append(f"unknown scan_type: {raw['scan_type']!r}")
    if raw.get("hub_code") not in (None, "") and raw["hub_code"] not in KNOWN_HUBS:
        errors.append(f"unknown hub_code: {raw['hub_code']!r}")
    if raw.get("event_ts") not in (None, ""):
        try:
            datetime.fromisoformat(raw["event_ts"])
        except (ValueError, TypeError):
            errors.append(f"unparseable event_ts: {raw['event_ts']!r}")
    if raw.get("weight_kg") is not None:
        try:
            if float(raw["weight_kg"]) <= 0:
                errors.append("weight_kg must be positive")
        except (TypeError, ValueError):
            errors.append("weight_kg is not a number")
    return errors


def parse_event(raw: dict) -> ScanEvent:
    """Parse a raw dict into a ScanEvent; raises ValueError on bad input."""
    errors = validate_event(raw)
    if errors:
        raise ValueError("; ".join(errors))
    known = set(REQUIRED_FIELDS) | {"weight_kg", "source_system"}
    extras = {k: v for k, v in raw.items() if k not in known}
    return ScanEvent(
        event_id=raw["event_id"],
        shipment_id=raw["shipment_id"],
        hub_code=raw["hub_code"],
        scan_type=raw["scan_type"],
        event_ts=datetime.fromisoformat(raw["event_ts"]),
        weight_kg=float(raw["weight_kg"]) if raw.get("weight_kg") is not None else None,
        source_system=raw.get("source_system", "hub-scanner"),
        extras=extras,
    )


def generate_events(n: int = 200, seed: int = 42) -> list[dict]:
    """Generate n deterministic synthetic scan events (raw dicts)."""
    rng = random.Random(seed)
    base = datetime(2026, 11, 25, 0, 0, tzinfo=timezone.utc)
    events: list[dict] = []
    for i in range(n):
        shipment = f"SHIP-{rng.randint(1000, 1099):04d}"
        scan = rng.choice(SCAN_TYPES)
        ts = base + timedelta(minutes=rng.randint(0, 1439), seconds=rng.randint(0, 59))
        events.append(
            {
                "event_id": f"evt-{i:05d}",
                "shipment_id": shipment,
                "hub_code": rng.choice(KNOWN_HUBS),
                "scan_type": scan,
                "event_ts": ts.isoformat(),
                "weight_kg": round(rng.uniform(0.2, 32.0), 2),
                "source_system": "hub-scanner",
            }
        )
    # A few realistic messes: one exact duplicate (re-delivery) and one late
    # event, so the pipeline's dedupe and watermark paths are exercised.
    # Events are emitted in event-time order (arrival order in a real stream);
    # the duplicate and the late event arrive last, as re-deliveries do.
    events.sort(key=lambda e: e["event_ts"])
    if n >= 10:
        events.append(dict(events[3]))
        late = dict(events[7])
        late["event_id"] = "evt-late-00001"
        late["event_ts"] = (base - timedelta(hours=5)).isoformat()
        events.append(late)
    return events
