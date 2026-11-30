"""Synthetic marketing events for the MarTech streaming platform.

All data is synthetic and seeded (seed 42). No real PayPal, advertiser,
campaign, or user data is used, and nothing here is a claim about any real
company's traffic. Mirrors the event stream a Marketing Technology
Platform ingests: impressions, clicks, conversions, and signups across
paid channels, keyed to campaigns and users.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

EVENT_TYPES = ("impression", "click", "conversion", "signup")
CHANNELS = ("paid_search", "paid_social", "display", "email", "video")
DEVICES = ("desktop", "mobile", "tablet")
CAMPAIGNS = ("spring_launch", "summer_sale", "loyalty_push", "winback_q3", "brand_awareness")

REQUIRED_FIELDS = ("event_id", "user_id", "campaign_id", "channel",
                   "event_type", "event_time", "device")


def generate_events(n: int = 5000, seed: int = 42) -> list[dict]:
    """Deterministic synthetic marketing events over 7 days."""
    rng = random.Random(seed)
    base = datetime(2026, 11, 20, 0, 0, tzinfo=timezone.utc)
    events = []
    for i in range(n):
        event_type = rng.choices(
            EVENT_TYPES, weights=(55, 30, 10, 5))[0]
        value = 0.0
        if event_type == "conversion":
            value = round(rng.uniform(5.0, 250.0), 2)
        elif event_type == "signup":
            value = 1.0
        events.append({
            "event_id": f"evt-{i:06d}",
            "user_id": f"user-{rng.randint(1, 1200):05d}",
            "campaign_id": rng.choice(CAMPAIGNS),
            "channel": rng.choice(CHANNELS),
            "event_type": event_type,
            "event_time": (base + timedelta(
                minutes=rng.randint(0, 7 * 24 * 60))).isoformat(),
            "device": rng.choice(DEVICES),
            "value": value,
            "session_id": f"sess-{rng.randint(1, 3000):05d}",
        })
    # A few planted bad rows, the way real feeds arrive: a duplicate,
    # an unknown channel, a negative value, and a missing user.
    events.append(dict(events[10]))
    events.append({**events[20], "event_id": "evt-bad-01", "channel": "smoke_signal"})
    events.append({**events[30], "event_id": "evt-bad-02", "value": -12.5})
    events.append({**events[40], "event_id": "evt-bad-03", "user_id": ""})
    return events


def validate_event(event: dict) -> list[str]:
    """Return a list of validation errors; empty means the event is valid."""
    errors = []
    for field in REQUIRED_FIELDS:
        if field not in event or event[field] in ("", None):
            errors.append(f"missing_or_empty:{field}")
    if event.get("event_type") not in EVENT_TYPES:
        errors.append(f"invalid:event_type={event.get('event_type')}")
    if event.get("channel") not in CHANNELS:
        errors.append(f"invalid:channel={event.get('channel')}")
    if event.get("campaign_id") not in CAMPAIGNS:
        errors.append(f"invalid:campaign_id={event.get('campaign_id')}")
    value = event.get("value")
    if value is not None and not isinstance(value, (int, float)):
        errors.append("invalid:value_not_numeric")
    elif isinstance(value, (int, float)) and value < 0:
        errors.append("invalid:value_negative")
    if event.get("device") not in DEVICES:
        errors.append(f"invalid:device={event.get('device')}")
    return errors


def event_date(event: dict) -> str:
    """YYYY-MM-DD partition key for an event (its event_time date)."""
    return event["event_time"][:10]
