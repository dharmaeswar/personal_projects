import json
import threading
import urllib.request

import pytest

from cost_optimizer import api as api_mod


@pytest.fixture(scope="module")
def server():
    api_mod.reset_store()
    httpd = api_mod.ThreadingHTTPServer(("127.0.0.1", 0), api_mod.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d" % httpd.server_address[1]
    httpd.shutdown()


def post(base, path, payload):
    request = urllib.request.Request(base + path, method="POST",
                                     data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as response:
        return response.status, json.loads(response.read())


def get(base, path):
    with urllib.request.urlopen(base + path) as response:
        return response.status, json.loads(response.read())


def test_health(server):
    status, body = get(server, "/health")
    assert status == 200 and body == {"status": "ok"}


def test_billing_ingest_then_recommendations_round_trip(server):
    rows = [{"service": "audience-api", "date": "2026-11-10", "resource_id": "api-1",
             "team": "seam", "cost_usd": 100.0,
             "tags": {"team": "seam", "cost-center": "cc-4100", "environment": "prod"}},
            {"service": "audience-api", "date": "2026-11-10", "resource_id": "api-1",
             "team": "seam", "cost_usd": -1.0,
             "tags": {"team": "seam", "cost-center": "cc-4100", "environment": "prod"}}]
    status, body = post(server, "/billing", rows)
    assert status == 200
    assert body["accepted_count"] == 1 and body["quarantined_count"] == 1
    status, body = get(server, "/recommendations")
    assert status == 200
    assert body["chargeback"]["total_usd"] == 100.0
    assert "recommendations" in body


def test_non_array_body_rejected(server):
    request = urllib.request.Request(server + "/billing", method="POST",
                                     data=b'{"not": "a list"}',
                                     headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(request)
    assert exc.value.code == 400


def test_unknown_route_is_404(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(server + "/nope")
    assert exc.value.code == 404
