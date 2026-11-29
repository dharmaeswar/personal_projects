"""End-to-end tests for the consent HTTP API (live server, real HTTP)."""

import json
import urllib.error
import urllib.request

import pytest

from consent.api import run


@pytest.fixture(scope="module")
def base_url():
    server = run(port=0)
    import threading
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _request(base_url, method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base_url + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_health(base_url):
    status, body = _request(base_url, "GET", "/health")
    assert status == 200 and body["status"] == "ok"


def test_create_get_update_flow(base_url):
    status, body = _request(base_url, "POST", "/consent",
                            {"user_id": "api-user-1", "region": "EU"})
    assert status == 201
    assert body["purposes"]["analytics"] is False

    status, body = _request(base_url, "GET", "/consent/api-user-1")
    assert status == 200 and body["version"] == 1

    status, body = _request(base_url, "POST", "/consent/api-user-1",
                            {"purposes": {"analytics": True},
                             "expected_version": 1})
    assert status == 200 and body["version"] == 2
    assert body["purposes"]["analytics"] is True


def test_version_conflict_returns_409(base_url):
    _request(base_url, "POST", "/consent",
             {"user_id": "api-user-2", "region": "US"})
    status, body = _request(base_url, "POST", "/consent/api-user-2",
                            {"purposes": {"ads": False}, "expected_version": 99})
    assert status == 409
    assert "version conflict" in body["error"]


def test_bad_purpose_returns_400(base_url):
    status, body = _request(base_url, "POST", "/consent",
                            {"user_id": "api-user-3", "region": "EU",
                             "purposes": {"tracking": True}})
    assert status == 400


def test_missing_user_returns_404(base_url):
    status, body = _request(base_url, "GET", "/consent/no-such-user")
    assert status == 404


def test_experience_endpoint(base_url):
    status, body = _request(
        base_url, "GET", "/ui/consent-experience?region=US-CA&surface=mobile")
    assert status == 200
    assert body["experience_id"] == "consent-us-ca-mobile"
    assert body["screens"]


def test_experience_bad_region_returns_400(base_url):
    status, body = _request(
        base_url, "GET", "/ui/consent-experience?region=XX&surface=web")
    assert status == 400


def test_erase_flow(base_url):
    _request(base_url, "POST", "/consent",
             {"user_id": "api-user-4", "region": "US"})
    status, body = _request(base_url, "DELETE", "/consent/api-user-4")
    assert status == 200
    assert all(v is False for v in body["purposes"].values())
    assert body["history"][-1]["action"] == "erased"
