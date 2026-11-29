import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shipment_stream.events import ScanEvent, parse_event  # noqa: E402
from shipment_stream.transforms import (  # noqa: E402
    WatermarkTracker,
    dedupe,
    hub_throughput,
    normalize,
    window_aggregate,
)

BASE = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)


def _ev(event_id, shipment="SHIP-1001", hub="MEM", scan="arrive", ts=None, weight=2.5):
    # Build ScanEvent directly (not via parse_event) so normalize's own
    # canonicalization/quarantine paths can be tested on raw codes.
    return ScanEvent(
        event_id=event_id,
        shipment_id=shipment,
        hub_code=hub,
        scan_type=scan,
        event_ts=ts or BASE,
        weight_kg=weight,
    )


def test_dedupe_keeps_first():
    a = _ev("e1")
    b = _ev("e1", scan="depart")
    unique, dups = dedupe([a, b, _ev("e2")])
    assert len(unique) == 2 and len(dups) == 1
    assert unique[0].scan_type == "arrive"


def test_normalize_canonicalizes_codes():
    ev = _ev("e1", hub=" mem ", scan="ARRIVE")
    clean, quarantined = normalize([ev])
    assert len(clean) == 1 and clean[0].hub_code == "MEM"
    assert clean[0].scan_type == "arrive"
    assert quarantined == []


def test_normalize_quarantines_unknown_hub():
    ev = _ev("e1", hub="ZZZ")
    clean, quarantined = normalize([ev])
    assert clean == [] and len(quarantined) == 1
    assert "hub_code" in quarantined[0][1]


def test_watermark_marks_late_events():
    tracker = WatermarkTracker(allowed_lateness=timedelta(minutes=10))
    tracker.observe(BASE + timedelta(hours=2))
    assert tracker.is_late(BASE + timedelta(hours=1, minutes=55)) is False
    assert tracker.is_late(BASE) is True


def test_window_aggregate_groups_by_hour_and_hub():
    events = [
        _ev("e1", hub="MEM", ts=BASE),
        _ev("e2", hub="MEM", ts=BASE + timedelta(minutes=30)),
        _ev("e3", hub="DFW", ts=BASE),
        _ev("e4", hub="MEM", ts=BASE + timedelta(hours=1)),
    ]
    counts = window_aggregate(events)
    assert counts[("MEM", BASE.replace(minute=0, second=0, microsecond=0), "arrive")] == 2
    assert counts[("DFW", BASE.replace(minute=0, second=0, microsecond=0), "arrive")] == 1
    assert len(counts) == 3


def test_hub_throughput_sums_windows():
    events = [_ev(f"e{i}", hub="MEM") for i in range(3)] + [_ev("e9", hub="DFW")]
    totals = hub_throughput(window_aggregate(events))
    assert totals == {"MEM": 3, "DFW": 1}
