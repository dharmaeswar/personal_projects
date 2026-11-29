import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipment_stream.events import (  # noqa: E402
    generate_events,
    parse_event,
    validate_event,
)


def test_valid_event_passes_validation():
    raw = generate_events(1, seed=1)[0]
    assert validate_event(raw) == []


def test_missing_field_flagged():
    raw = generate_events(1, seed=1)[0]
    del raw["shipment_id"]
    assert any("shipment_id" in e for e in validate_event(raw))


def test_unknown_scan_type_flagged():
    raw = generate_events(1, seed=1)[0]
    raw["scan_type"] = "teleported"
    assert any("scan_type" in e for e in validate_event(raw))


def test_unknown_hub_flagged():
    raw = generate_events(1, seed=1)[0]
    raw["hub_code"] = "XXX"
    assert any("hub_code" in e for e in validate_event(raw))


def test_negative_weight_flagged():
    raw = generate_events(1, seed=1)[0]
    raw["weight_kg"] = -1.0
    assert any("weight_kg" in e for e in validate_event(raw))


def test_parse_event_roundtrip():
    raw = generate_events(1, seed=1)[0]
    ev = parse_event(raw)
    assert ev.event_id == raw["event_id"]
    assert ev.shipment_id == raw["shipment_id"]
    assert ev.event_ts == datetime.fromisoformat(raw["event_ts"])


def test_parse_event_rejects_bad_input():
    raw = generate_events(1, seed=1)[0]
    raw["scan_type"] = "nope"
    try:
        parse_event(raw)
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_generate_events_is_deterministic():
    assert generate_events(50, seed=7) == generate_events(50, seed=7)
    assert generate_events(50, seed=7) != generate_events(50, seed=8)


def test_generate_events_includes_duplicate_and_late():
    events = generate_events(20, seed=3)
    ids = [e["event_id"] for e in events]
    assert len(ids) != len(set(ids))  # one exact re-delivery
    base = datetime(2026, 11, 25, 0, 0, tzinfo=timezone.utc)
    assert any(datetime.fromisoformat(e["event_ts"]) < base for e in events)
