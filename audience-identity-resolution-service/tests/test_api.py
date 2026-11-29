import json
import threading
import urllib.request

import pytest

from identity_service.api import IdentityService, make_handler
from identity_service.metrics import MetricsRegistry
from http.server import ThreadingHTTPServer

EVENTS = [
    {"ts": "2026-11-20T19:02:11Z", "identifiers": {"device_id": "tv-1", "email_hash": "e-1"},
     "channel": "ctv", "event_type": "impression"},
    {"ts": "2026-11-21T08:15:02Z", "identifiers": {"maid": "m-1", "email_hash": "e-1"},
     "channel": "mobile", "event_type": "click"},
]


@pytest.fixture()
def service():
    svc = IdentityService()
    svc.ingest_events(EVENTS)
    return svc


def test_lookup_resolves_any_member_to_the_cluster(service):
    result = service.lookup("maid", "m-1")
    assert result["cluster_id"] == "device_id:tv-1"
    assert result["identifiers"] == ["device_id:tv-1", "email_hash:e-1", "maid:m-1"]
    assert result["profile"]["event_count"] == 2


def test_lookup_unknown_identifier_returns_none(service):
    assert service.lookup("device_id", "nope") is None


def test_lookup_rejects_unknown_identifier_type(service):
    with pytest.raises(ValueError):
        service.lookup("ssn", "123")


def test_later_batch_can_merge_two_clusters(service):
    service.ingest_events([
        {"ts": "2026-11-22T10:00:00Z", "identifiers": {"cookie_id": "c-9"},
         "channel": "desktop", "event_type": "pageview"},
    ])
    assert len(service.profiles) == 2
    service.ingest_events([
        {"ts": "2026-11-22T11:00:00Z",
         "identifiers": {"cookie_id": "c-9", "email_hash": "e-1"},
         "channel": "desktop", "event_type": "click"},
    ])
    assert len(service.profiles) == 1
    merged = service.lookup("cookie_id", "c-9")
    assert merged["profile"]["event_count"] == 4


def test_service_evaluate_segments(service):
    result = service.evaluate({"mobile": {"all": [
        {"field": "channels", "op": "contains", "value": "mobile"}]}})
    assert result == {"mobile": ["device_id:tv-1"]}


def test_metrics_snapshot_reports_counters_and_percentiles():
    registry = MetricsRegistry()
    registry.incr("hits", 3)
    for sample in (0.001, 0.002, 0.003, 0.010):
        registry.observe("lookup", sample)
    snap = registry.snapshot()
    assert snap["counters"]["hits"] == 3
    timer = snap["timers"]["lookup"]
    assert timer["count"] == 4
    assert timer["max_ms"] == 10.0
    assert timer["p50_ms"] >= 2.0


def _request(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode())


def test_http_round_trip():
    service = IdentityService()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(service))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = _request(base + "/health")
        assert status == 200 and body == {"status": "ok"}
        status, body = _request(base + "/events", {"events": EVENTS})
        assert status == 200 and body["accepted"] == 2
        status, body = _request(base + "/identities/device_id/tv-1")
        assert status == 200 and body["cluster_id"] == "device_id:tv-1"
        status, body = _request(base + "/segments/evaluate", {"segments": {
            "ctv": {"all": [{"field": "channels", "op": "contains", "value": "ctv"}]}}})
        assert status == 200 and body == {"ctv": ["device_id:tv-1"]}
    finally:
        server.shutdown()
        server.server_close()
