"""Tests for the GEICO journey-trigger feed addition (trigger_feed.py)."""

import json

from identity_service.api import IdentityService
from identity_service import trigger_feed as feed
from identity_service.segments import Segment

EVENTS_BATCH_1 = [
    # One person: TV + phone + desktop, linked by a shared hashed email.
    {"ts": "2026-11-20T19:02:11Z", "identifiers": {"device_id": "tv-100", "email_hash": "e-aaa"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-21T08:15:02Z", "identifiers": {"maid": "m-100", "email_hash": "e-aaa"},
     "channel": "mobile", "event_type": "click"},
    {"ts": "2026-11-21T09:31:55Z", "identifiers": {"cookie_id": "c-100", "email_hash": "e-aaa"},
     "channel": "desktop", "event_type": "conversion"},
    # A second person: phone only, 2 events — below the segment threshold.
    {"ts": "2026-11-20T12:00:00Z", "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "impression"},
    {"ts": "2026-11-22T12:05:00Z", "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "impression"},
]

# Batch 2 adds a third event for the phone-only person, so they enter
# the segment; nothing changes for the first person.
EVENTS_BATCH_2 = [
    {"ts": "2026-11-23T10:00:00Z", "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "click"},
]


def _segment():
    return Segment.from_dict(
        "multi_channel",
        {"all": [{"field": "event_count", "op": ">=", "value": 3}]},
    )


def _profiles_after(events):
    service = IdentityService()
    service.ingest_events(events)
    return service.profiles


def test_first_batch_fires_entered_for_matching_identities():
    profiles = _profiles_after(EVENTS_BATCH_1)
    events, quarantined, manifest = feed.build_trigger_feed(
        {}, profiles, [_segment()], generated_at="2026-12-08T00:00:00+00:00"
    )
    assert quarantined == []
    assert manifest["multi_channel"] == {"entered": 1, "exited": 0, "quarantined": 0}
    assert len(events) == 1
    event = events[0]
    assert event.trigger_type == "audience_entered"
    assert event.contact_key == "e-aaa"  # hashed email preferred as key
    assert event.channels == ["ctv", "desktop", "mobile"]
    assert event.event_count == 3
    assert event.generated_at == "2026-12-08T00:00:00+00:00"


def test_second_batch_fires_only_the_new_entrant():
    profiles_1 = _profiles_after(EVENTS_BATCH_1)
    previous = feed.membership_snapshot(profiles_1, [_segment()])
    profiles_2 = _profiles_after(EVENTS_BATCH_1 + EVENTS_BATCH_2)
    events, quarantined, manifest = feed.build_trigger_feed(
        previous, profiles_2, [_segment()]
    )
    assert quarantined == []
    assert manifest["total"] == {"entered": 1, "exited": 0, "quarantined": 0}
    assert len(events) == 1
    # Phone-only identity has no hashed email: cluster ID is the key.
    assert events[0].contact_key == events[0].cluster_id
    assert events[0].event_count == 3


def test_exit_fires_when_identity_leaves_segment():
    profiles = _profiles_after(EVENTS_BATCH_1)
    current = feed.membership_snapshot(profiles, [_segment()])
    member = next(iter(current["multi_channel"]))
    # The member matched the >=3 segment before; under a stricter >=5
    # rule it no longer matches, while its profile still exists.
    strict = Segment.from_dict(
        "high_activity",
        {"all": [{"field": "event_count", "op": ">=", "value": 5}]},
    )
    events, quarantined, manifest = feed.build_trigger_feed(
        {"high_activity": {member}}, profiles, [strict]
    )
    assert quarantined == []
    assert manifest["high_activity"]["exited"] == 1
    assert events[0].trigger_type == "audience_exited"
    assert events[0].cluster_id == member
    assert events[0].contact_key == "e-aaa"


def test_missing_profile_is_quarantined_not_dropped_silently():
    profiles = _profiles_after(EVENTS_BATCH_1)
    # Previous snapshot claims a member the current profiles lack.
    events, quarantined, manifest = feed.build_trigger_feed(
        {"multi_channel": {"ghost-cluster"}}, profiles, [_segment()]
    )
    assert manifest["multi_channel"]["quarantined"] == 1
    assert quarantined[0]["reason"] == "profile missing for member cluster"
    assert all(e.cluster_id != "ghost-cluster" for e in events)


def test_event_ids_are_deterministic_and_unique_per_trigger():
    profiles = _profiles_after(EVENTS_BATCH_1)
    first, _, _ = feed.build_trigger_feed({}, profiles, [_segment()])
    second, _, _ = feed.build_trigger_feed({}, profiles, [_segment()])
    assert [e.event_id for e in first] == [e.event_id for e in second]
    assert len({e.event_id for e in first}) == len(first)


def test_jsonl_round_trips():
    profiles = _profiles_after(EVENTS_BATCH_1)
    events, _, _ = feed.build_trigger_feed({}, profiles, [_segment()])
    text = feed.render_jsonl(events)
    rows = [json.loads(line) for line in text.strip().splitlines()]
    assert len(rows) == 1
    assert rows[0]["trigger_type"] == "audience_entered"
    assert rows[0]["segment"] == "multi_channel"
    assert rows[0]["contact_key"] == "e-aaa"
