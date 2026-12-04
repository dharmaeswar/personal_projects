"""Demo: ingest synthetic cross-device events, resolve identities,
evaluate two audience segments, and print metrics.

Run:  python run_demo.py
All data is synthetic. No real person, device, or advertiser exists here.
"""

from identity_service import audience_export
from identity_service.api import IdentityService
from identity_service.segments import Segment

EVENTS = [
    # One person: TV + phone + desktop, linked by a shared hashed email.
    {"ts": "2026-11-20T19:02:11Z", "identifiers": {"device_id": "tv-100", "email_hash": "e-aaa"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-20T19:04:40Z", "identifiers": {"device_id": "tv-100"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-21T08:15:02Z", "identifiers": {"maid": "m-100", "email_hash": "e-aaa"},
     "channel": "mobile", "event_type": "click"},
    {"ts": "2026-11-21T09:31:55Z", "identifiers": {"cookie_id": "c-100", "email_hash": "e-aaa"},
     "channel": "desktop", "event_type": "conversion"},
    # A second person: phone only.
    {"ts": "2026-11-20T12:00:00Z", "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "impression"},
    {"ts": "2026-11-22T12:05:00Z", "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "impression"},
    # A household stream: two devices behind one household ID.
    {"ts": "2026-11-19T20:00:00Z", "identifiers": {"device_id": "tv-300", "household_id": "h-300"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-19T20:30:00Z", "identifiers": {"device_id": "tv-301", "household_id": "h-300"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-19T21:00:00Z", "identifiers": {"device_id": "tv-300"},
     "channel": "ctv", "event_type": "impression"},
    # Two bad rows: unknown channel, unparseable timestamp.
    {"ts": "2026-11-20T00:00:00Z", "identifiers": {"device_id": "tv-x"},
     "channel": "billboard", "event_type": "impression"},
    {"ts": "not-a-date", "identifiers": {"device_id": "tv-y"},
     "channel": "ctv", "event_type": "impression"},
]

SEGMENTS = {
    "ctv_heavy": {
        "all": [
            {"field": "channels", "op": "contains", "value": "ctv"},
            {"field": "event_count", "op": ">=", "value": 3},
        ]
    },
    "cross_device": {
        "all": [
            {"field": "identifier_types", "op": "contains", "value": "maid"},
            {"field": "identifier_types", "op": "contains", "value": "cookie_id"},
        ]
    },
}


def main() -> None:
    service = IdentityService()
    report = service.ingest_events(EVENTS, quarantine_threshold=0.25)
    print("ingest report:", report)
    print(f"identity clusters: {len(service.profiles)}")
    for cluster_id, profile in sorted(service.profiles.items()):
        print(f"  {cluster_id}: {profile.event_count} events, "
              f"channels={profile.channels}, types={profile.identifier_types}")
    print("lookup device_id:tv-100 ->", service.lookup("device_id", "tv-100"))
    print("segments:", service.evaluate(SEGMENTS))
    print("metrics:", service.metrics.snapshot())
    heavy = Segment.from_dict("ctv_heavy", SEGMENTS["ctv_heavy"])
    rows = audience_export.build_transfer_rows(service.profiles, heavy)
    valid, quarantined = audience_export.validate_rows(rows)
    print("audience export (ctv_heavy):", len(valid), "valid,",
          len(quarantined), "quarantined")
    print(audience_export.rows_to_csv(valid).strip())
    print("manifest:", audience_export.transfer_manifest("ctv_heavy", valid, quarantined))


if __name__ == "__main__":
    main()
