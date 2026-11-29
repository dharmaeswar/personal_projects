import pytest

from identity_service.graph import IdentityGraph
from identity_service.profiles import build_profiles
from identity_service.segments import Condition, Segment, evaluate_segments

EVENTS = [
    {"ts": "2026-11-20T19:02:11Z", "identifiers": {"device_id": "tv-1", "email_hash": "e-1"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-20T19:04:40Z", "identifiers": {"device_id": "tv-1"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-21T08:15:02Z", "identifiers": {"maid": "m-1", "email_hash": "e-1"},
     "channel": "mobile", "event_type": "click"},
    {"ts": "2026-11-20T12:00:00Z", "identifiers": {"maid": "m-2"},
     "channel": "mobile", "event_type": "impression"},
]


@pytest.fixture()
def profiles():
    return build_profiles(IdentityGraph(), EVENTS)


def test_profiles_merge_cross_device_events_into_one_identity(profiles):
    assert len(profiles) == 2
    merged = profiles["device_id:tv-1"]
    assert merged.event_count == 3
    assert merged.channels == ["ctv", "mobile"]
    assert merged.identifier_types == ["device_id", "email_hash", "maid"]
    assert merged.event_types == {"click": 1, "impression": 2}


def test_profile_first_and_last_seen_span_events(profiles):
    merged = profiles["device_id:tv-1"]
    assert merged.first_seen.startswith("2026-11-20T19:02:11")
    assert merged.last_seen.startswith("2026-11-21T08:15:02")


def test_segment_all_conditions_must_hold(profiles):
    segment = Segment.from_dict("ctv_heavy", {"all": [
        {"field": "channels", "op": "contains", "value": "ctv"},
        {"field": "event_count", "op": ">=", "value": 3},
    ]})
    assert evaluate_segments(profiles, [segment]) == {"ctv_heavy": ["device_id:tv-1"]}


def test_segment_any_combinator(profiles):
    segment = Segment.from_dict("any_mobile", {"any": [
        {"field": "channels", "op": "contains", "value": "mobile"},
        {"field": "event_count", "op": ">", "value": 100},
    ]})
    result = evaluate_segments(profiles, [segment])
    assert result["any_mobile"] == ["device_id:tv-1", "maid:m-2"]


def test_segment_in_operator_on_identifier_types(profiles):
    segment = Segment.from_dict("has_email", {"all": [
        {"field": "identifier_types", "op": "contains", "value": "email_hash"},
    ]})
    assert evaluate_segments(profiles, [segment])["has_email"] == ["device_id:tv-1"]


def test_unknown_field_fails_at_definition_time():
    with pytest.raises(ValueError):
        Condition(field="shoe_size", op="==", value=9)


def test_unknown_operator_fails_at_definition_time():
    with pytest.raises(ValueError):
        Condition(field="event_count", op="~=", value=3)


def test_segment_requires_a_condition():
    with pytest.raises(ValueError):
        Segment(name="empty", conditions=[])
