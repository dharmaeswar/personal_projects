import json
import threading

import pytest
from event_intel.api import make_handler
from event_intel.auth import TokenStore
from event_intel.observability import Metrics, percentile
from event_intel.store import EventStore

from http.server import ThreadingHTTPServer
from urllib import request as urlrequest
from urllib.error import HTTPError


def test_percentile_known_values():
    assert percentile([10, 20, 30, 40, 50], 50) == 30
    assert percentile([10, 20, 30, 40, 50], 95) == 50
    assert percentile([7], 50) == 7
    assert percentile([], 95) == 0.0


def test_record_request_counts_and_error_rate():
    m = Metrics()
    for _ in range(9):
        m.record_request("GET /v1/alerts", 200, 12.0)
    m.record_request("GET /v1/alerts", 500, 300.0)
    snap = m.snapshot()
    ep = snap["endpoints"]["GET /v1/alerts"]
    assert ep["requests"] == 10
    assert ep["errors"] == 1
    assert ep["error_rate"] == 0.1
    assert ep["latency_ms"]["max"] == 300.0


def test_latency_percentiles_from_samples():
    m = Metrics()
    for ms in [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]:
        m.record_request("POST /v1/events", 201, ms)
    ep = m.snapshot()["endpoints"]["POST /v1/events"]
    assert ep["latency_ms"]["p50"] == 50
    assert ep["latency_ms"]["p95"] == 100


def test_lag_and_counters():
    m = Metrics()
    m.record_lag(120.0)
    m.record_lag(480.0)
    m.record_events_ingested(5)
    m.record_dlq(2)
    snap = m.snapshot()
    assert snap["consumer_lag_ms"]["latest"] == 480.0
    assert snap["consumer_lag_ms"]["max"] == 480.0
    assert snap["events_ingested"] == 5
    assert snap["dlq_routed"] == 2


def test_render_text_is_prometheus_shaped():
    m = Metrics()
    m.record_request("GET /health", 200, 3.0)
    m.record_events_ingested(4)
    text = m.render_text()
    assert 'event_intel_http_requests_total{endpoint="GET /health"} 1' in text
    assert "event_intel_events_ingested_total 4" in text
    assert "event_intel_consumer_lag_ms 0.0" in text


def test_incident_summary_names_worst_endpoint():
    m = Metrics()
    for _ in range(10):
        m.record_request("GET /health", 200, 5.0)
    for _ in range(4):
        m.record_request("POST /v1/events", 500, 900.0)
    summary = m.incident_summary()
    assert "Highest error rate: POST /v1/events" in summary
    assert "Slowest endpoint: POST /v1/events" in summary
    assert "p95 900.0ms" in summary


def test_incident_summary_empty():
    assert Metrics().incident_summary().startswith("No requests recorded")


def test_concurrent_recording_is_lossless():
    m = Metrics()

    def worker():
        for _ in range(250):
            m.record_request("GET /health", 200, 1.0)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert m.snapshot()["endpoints"]["GET /health"]["requests"] == 1000


def test_metrics_endpoint_serves_live_counts():
    store = EventStore()
    tokens = TokenStore()
    read_token = tokens.mint_token(["alerts:read"])
    metrics = Metrics()
    httpd = ThreadingHTTPServer(
        ("127.0.0.1", 0), make_handler(store, tokens, metrics)
    )
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        req = urlrequest.Request(
            base + "/v1/alerts", headers={"Authorization": f"Bearer {read_token}"}
        )
        with urlrequest.urlopen(req) as resp:
            assert resp.status == 200
            json.loads(resp.read().decode())
        with urlrequest.urlopen(base + "/metrics") as resp:
            assert resp.status == 200
            assert "text/plain" in resp.headers.get("Content-Type", "")
            text = resp.read().decode()
        assert 'event_intel_http_requests_total{endpoint="GET /v1/alerts"} 1' in text
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_metrics_endpoint_needs_no_auth():
    store = EventStore()
    tokens = TokenStore()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, tokens))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        with urlrequest.urlopen(base + "/metrics") as resp:
            assert resp.status == 200
    except HTTPError as exc:
        pytest.fail(f"/metrics should not require auth, got {exc.code}")
    finally:
        httpd.shutdown()
        httpd.server_close()
