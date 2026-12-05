"""Tests added for the IQVIA Senior Software Engineer (React) role.

Covers the two backend additions for that role: the Postgres-modeled
``SqliteIdentityStore`` (storage.py) and the dashboard endpoints
``GET /clusters`` and ``GET /quarantine`` (api.py).
"""

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from identity_service.api import IdentityService, make_handler
from identity_service.storage import POSTGRES_DDL, SqliteIdentityStore

EVENTS = [
    {"ts": "2026-11-20T19:02:11Z",
     "identifiers": {"device_id": "tv-100", "email_hash": "e-aaa"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-21T08:15:02Z",
     "identifiers": {"maid": "m-100", "email_hash": "e-aaa"},
     "channel": "mobile", "event_type": "click"},
    {"ts": "2026-11-20T12:00:00Z",
     "identifiers": {"maid": "m-200"},
     "channel": "mobile", "event_type": "impression"},
    {"ts": "2026-11-20T00:00:00Z",
     "identifiers": {"device_id": "tv-x"},
     "channel": "billboard", "event_type": "impression"},
]


def _service_with_events():
    service = IdentityService()
    service.ingest_events(EVENTS)
    return service


def test_storage_round_trip():
    store = SqliteIdentityStore()
    try:
        service = _service_with_events()
        assert store.save_events(service._accepted_events) == 3
        assert store.count_events() == 3
        assert store.save_clusters(service.profiles) == 2
        clusters = store.list_clusters()
        assert len(clusters) == 2
        # The cross-device identity has the most events, so it sorts first.
        assert clusters[0]["event_count"] == 2
        assert clusters[0]["identifiers"] == [
            "device_id:tv-100", "email_hash:e-aaa", "maid:m-100",
        ]
        # Identifier -> cluster lookup is a single indexed query.
        assert store.lookup("maid:m-100") == clusters[0]["cluster_id"]
        assert store.lookup("maid:m-200") == clusters[1]["cluster_id"]
        assert store.lookup("maid:nope") is None
        # Re-saving the same clusters upserts instead of duplicating.
        assert store.save_clusters(service.profiles) == 2
        assert len(store.list_clusters()) == 2
    finally:
        store.close()


def test_storage_records_export():
    store = SqliteIdentityStore()
    try:
        export_id = store.record_export(
            "ctv_heavy", "s3://audience-exports/ctv_heavy.csv",
            {"valid_rows": 2, "quarantined_rows": 0, "exported_at": "2026-12-05"},
        )
        assert export_id == 1
    finally:
        store.close()


def test_postgres_ddl_names_all_four_tables():
    for table in (
        "identity_events", "identity_clusters",
        "identity_links", "audience_exports",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in POSTGRES_DDL
    assert "TIMESTAMPTZ" in POSTGRES_DDL
    assert "JSONB" in POSTGRES_DDL


def test_list_clusters_orders_by_event_count():
    service = _service_with_events()
    clusters = service.list_clusters()
    assert [c["cluster_id"] for c in clusters] == [
        "device_id:tv-100", "maid:m-200",
    ]
    assert clusters[0]["event_count"] == 2
    assert clusters[1]["event_count"] == 1


def test_quarantined_rows_kept_with_reason():
    service = _service_with_events()
    quarantined = service.quarantined()
    assert len(quarantined) == 1
    assert quarantined[0]["event"]["channel"] == "billboard"
    assert "billboard" in quarantined[0]["reason"]


def _request(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode())


def test_http_clusters_and_quarantine_endpoints():
    service = IdentityService()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = _request(base + "/events", {"events": EVENTS})
        assert status == 200 and body["accepted"] == 3
        status, body = _request(base + "/clusters")
        assert status == 200
        assert [c["cluster_id"] for c in body["clusters"]] == [
            "device_id:tv-100", "maid:m-200",
        ]
        status, body = _request(base + "/quarantine")
        assert status == 200
        assert len(body["quarantined"]) == 1
        assert body["quarantined"][0]["reason"]
    finally:
        server.shutdown()
        server.server_close()
