"""Tests for the PDI audience-export addition (CRM transfer file)."""

import csv
import io

from identity_service.api import IdentityService
from identity_service import audience_export as export
from identity_service.segments import Segment

EVENTS = [
    # One person: TV + phone + desktop, linked by a shared hashed email.
    {"ts": "2026-11-20T19:02:11Z", "identifiers": {"device_id": "tv-100", "email_hash": "e-aaa"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-21T08:15:02Z", "identifiers": {"maid": "m-100", "email_hash": "e-aaa"},
     "channel": "mobile", "event_type": "click"},
    {"ts": "2026-11-21T09:31:55Z", "identifiers": {"cookie_id": "c-100", "email_hash": "e-aaa"},
     "channel": "desktop", "event_type": "conversion"},
    # A second person: phone only, 2 events.
    {"ts": "2026-11-20T12:00:00Z", "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "impression"},
    {"ts": "2026-11-22T12:05:00Z", "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "impression"},
]


def _profiles():
    service = IdentityService()
    service.ingest_events(EVENTS)
    return service.profiles


def _segment():
    return Segment.from_dict(
        "multi_channel",
        {"all": [{"field": "event_count", "op": ">=", "value": 3}]},
    )


def test_build_rows_only_matching_profiles():
    rows = export.build_transfer_rows(_profiles(), _segment())
    assert len(rows) == 1  # only the 3-event cross-device identity matches
    row = rows[0]
    assert row["contact_key"] == "e-aaa"  # hashed email preferred as key
    assert row["channels"] == "ctv;desktop;mobile"
    assert row["event_count"] == 3
    assert row["first_seen"] == "2026-11-20T19:02:11+00:00"
    assert row["last_seen"] == "2026-11-21T09:31:55+00:00"


def test_contact_key_falls_back_to_cluster_id():
    profiles = _profiles()
    phone_only = next(p for p in profiles.values() if "e-aaa" not in str(p.identifiers))
    assert export.contact_key(phone_only) == phone_only.cluster_id


def test_validate_quarantines_duplicates_and_bad_rows():
    rows = export.build_transfer_rows(_profiles(), _segment())
    bad = dict(rows[0])
    bad["channels"] = ""
    no_id = dict(rows[0])
    no_id["cluster_id"] = ""
    valid, quarantined = export.validate_rows(rows + [dict(rows[0]), bad, no_id])
    assert len(valid) == 1
    reasons = sorted(q["reason"] for q in quarantined)
    assert reasons == [
        "duplicate cluster_id in this file",
        "missing cluster_id",
        "no channel",
    ]


def test_csv_round_trip():
    rows = export.build_transfer_rows(_profiles(), _segment())
    valid, _ = export.validate_rows(rows)
    text = export.rows_to_csv(valid)
    parsed = list(csv.DictReader(io.StringIO(text)))
    assert len(parsed) == 1
    assert parsed[0]["contact_key"] == "e-aaa"
    assert parsed[0]["channels"] == "ctv;desktop;mobile"
    assert parsed[0]["event_count"] == "3"


def test_manifest_counts_match_rows():
    rows = export.build_transfer_rows(_profiles(), _segment())
    valid, quarantined = export.validate_rows(rows)
    manifest = export.transfer_manifest("multi_channel", valid, quarantined)
    assert manifest["segment"] == "multi_channel"
    assert manifest["destination"] == "Salesforce Marketing Cloud"
    assert manifest["rows_valid"] == 1
    assert manifest["rows_quarantined"] == 0
    assert manifest["contact_keys"] == 1
    assert manifest["channels"] == {"ctv": 1, "desktop": 1, "mobile": 1}


def test_empty_segment_exports_empty_file():
    segment = Segment.from_dict(
        "nobody",
        {"all": [{"field": "event_count", "op": ">=", "value": 100}]},
    )
    rows = export.build_transfer_rows(_profiles(), segment)
    assert rows == []
    valid, quarantined = export.validate_rows(rows)
    manifest = export.transfer_manifest("nobody", valid, quarantined)
    assert manifest["rows_valid"] == 0
    assert manifest["channels"] == {}
