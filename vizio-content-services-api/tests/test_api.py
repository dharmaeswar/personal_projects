"""HTTP tests: real requests against the server on an ephemeral port."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from content_api.server import make_server


@pytest.fixture(scope="module")
def base_url():
    server = make_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    yield "http://%s:%d" % (host, port)
    server.shutdown()
    server.server_close()


def _req(base_url, method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base_url + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def test_health(base_url):
    status, payload = _req(base_url, "GET", "/health")
    assert status == 200
    assert payload["status"] == "ok"


def test_list_titles(base_url):
    status, payload = _req(base_url, "GET", "/v1/titles")
    assert status == 200
    assert payload["count"] == 12


def test_list_titles_genre_filter(base_url):
    status, payload = _req(base_url, "GET", "/v1/titles?genre=kids")
    assert status == 200
    assert payload["count"] == 2
    assert {t["id"] for t in payload["titles"]} == {"t004", "t010"}


def test_list_titles_bad_genre_is_400(base_url):
    status, payload = _req(base_url, "GET", "/v1/titles?genre=western")
    assert status == 400
    assert "genre" in payload["fields"]


def test_get_one_title(base_url):
    status, payload = _req(base_url, "GET", "/v1/titles/t003")
    assert status == 200
    assert payload["title"] == "Glacier Country"
    assert payload["genre"] == "documentary"


def test_get_missing_title_is_404(base_url):
    status, payload = _req(base_url, "GET", "/v1/titles/t999")
    assert status == 404
    assert payload["error"] == "not_found"


def test_recommendations_endpoint(base_url):
    status, payload = _req(base_url, "GET",
                           "/v1/titles/t001/recommendations")
    assert status == 200
    assert [r["id"] for r in payload["recommendations"]] == ["t007"]


def test_session_lifecycle(base_url):
    status, session = _req(base_url, "POST", "/v1/sessions",
                           {"title_id": "t002", "device_id": "tv-7"})
    assert status == 201
    assert session["status"] == "playing"
    sid = session["id"]

    status, updated = _req(base_url, "POST",
                           "/v1/sessions/%s/progress" % sid,
                           {"position_sec": 1200})
    assert status == 200
    assert updated["position_sec"] == 1200

    status, ended = _req(base_url, "POST",
                         "/v1/sessions/%s/end" % sid, {})
    assert status == 200
    assert ended["status"] == "ended"


def test_session_start_idempotent_over_http(base_url):
    headers = {"Idempotency-Key": "http-key-1"}
    _, first = _req(base_url, "POST", "/v1/sessions",
                    {"title_id": "t005", "device_id": "tv-9"}, headers)
    status, second = _req(base_url, "POST", "/v1/sessions",
                          {"title_id": "t005", "device_id": "tv-9"}, headers)
    assert status == 201
    assert first["id"] == second["id"]


def test_session_progress_past_runtime_is_400(base_url):
    _, session = _req(base_url, "POST", "/v1/sessions",
                      {"title_id": "t004", "device_id": "tv-3"})
    status, payload = _req(base_url, "POST",
                           "/v1/sessions/%s/progress" % session["id"],
                           {"position_sec": 99999})
    assert status == 400
    assert "position_sec" in payload["fields"]


def test_session_missing_device_is_400(base_url):
    status, payload = _req(base_url, "POST", "/v1/sessions",
                           {"title_id": "t001"})
    assert status == 400
    assert "device_id" in payload["fields"]


def test_unknown_route_is_404(base_url):
    status, payload = _req(base_url, "GET", "/v1/nope")
    assert status == 404


def test_metrics_counts_requests(base_url):
    _req(base_url, "GET", "/health")
    status, payload = _req(base_url, "GET", "/v1/metrics")
    assert status == 200
    assert payload["requests"].get("GET /health", 0) >= 1
