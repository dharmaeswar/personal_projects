"""API tests: self-serve metrics endpoints over a real local socket."""
import http.client
import threading

import pytest

from gtm_analytics.api import read_metrics, serve


@pytest.fixture
def api_server(conn):
    # Snapshot in the main thread: the in-memory SQLite connection is
    # bound to this thread, so the server thread reads the snapshot.
    snapshot = read_metrics(conn)
    server = serve(lambda: snapshot)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def get(server, path):
    client = http.client.HTTPConnection("127.0.0.1", server.server_address[1])
    client.request("GET", path)
    response = client.getresponse()
    body = response.read()
    client.close()
    import json
    return response.status, json.loads(body)


def test_read_metrics_lists_core_metrics(conn):
    metrics = {m["metric_name"]: m for m in read_metrics(conn)}
    assert metrics["total_recognised_revenue_usd"]["metric_value"] == 127083.33
    assert metrics["paying_accounts"]["metric_value"] == 3
    assert metrics["open_pipeline_usd"]["metric_value"] == 489000.0
    assert metrics["active_usage_accounts"]["metric_value"] == 4
    assert metrics["total_usage_tokens"]["metric_value"] == 6910000
    assert metrics["open_pipeline_usd:source:Outbound"]["metric_value"] == 246000.0


def test_health_endpoint(api_server):
    status, body = get(api_server, "/health")
    assert status == 200
    assert body == {"status": "ok"}


def test_metrics_endpoint(api_server):
    status, body = get(api_server, "/metrics")
    assert status == 200
    names = {m["metric_name"] for m in body["metrics"]}
    assert "win_rate" in names
    assert "retained_accounts_rate" in names
    assert "revenue_mom_change_pct" in names


def test_single_metric_endpoint(api_server):
    status, body = get(api_server, "/metrics/win_rate")
    assert status == 200
    assert body["metric_value"] == pytest.approx(2 / 3)
    assert body["unit"] == "ratio"


def test_unknown_metric_is_404(api_server):
    status, body = get(api_server, "/metrics/not_a_metric")
    assert status == 404
    assert "unknown metric" in body["error"]


def test_unknown_path_is_404(api_server):
    status, body = get(api_server, "/nope")
    assert status == 404
