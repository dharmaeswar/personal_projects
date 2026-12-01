"""Tests for the read-only REST API."""

import json
import threading
import urllib.request
import urllib.error

import pytest

from threat_intel import api as api_module
from threat_intel import correlate, normalize


@pytest.fixture(scope="module")
def server():
    conn, _ = correlate.build()
    httpd = api_module.serve(conn, port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield base
    httpd.shutdown()
    httpd.server_close()


def get(base, path):
    with urllib.request.urlopen(base + path) as resp:
        return resp.status, json.loads(resp.read())


def test_health(server):
    status, body = get(server, "/health")
    assert status == 200
    assert body == {"status": "ok"}


def test_list_indicators(server):
    status, body = get(server, "/indicators")
    assert status == 200
    assert len(body["indicators"]) == 10


def test_list_filtered(server):
    status, body = get(server, "/indicators?kind=domain&min_confidence=70")
    assert status == 200
    assert len(body["indicators"]) == 1
    assert body["indicators"][0]["value"] == "malicious-update.example.net"


def test_get_one_indicator(server):
    fp = normalize.fingerprint("203.0.113.88", "ipv4")
    status, body = get(server, f"/indicators/{fp}")
    assert status == 200
    assert body["value"] == "203.0.113.88"
    assert body["confidence"] == 89
    assert len(body["sightings"]) == 2
    assert {t["technique_id"] for t in body["ttps"]} == {"T1071.001", "T1573.002"}


def test_get_unknown_indicator_404(server):
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get(server, "/indicators/" + "0" * 64)
    assert excinfo.value.code == 404


def test_bad_min_confidence_400(server):
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get(server, "/indicators?min_confidence=abc")
    assert excinfo.value.code == 400
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get(server, "/indicators?min_confidence=101")
    assert excinfo.value.code == 400


def test_bad_kind_400(server):
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get(server, "/indicators?kind=email")
    assert excinfo.value.code == 400


def test_campaigns(server):
    status, body = get(server, "/campaigns")
    assert status == 200
    assert len(body["campaigns"]) == 2
    assert body["campaigns"][0]["campaign"] == "synthetic-campaign-boreal"


def test_unknown_path_404(server):
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        get(server, "/nope")
    assert excinfo.value.code == 404


def test_ttps_rollup(server):
    status, body = get(server, "/ttps")
    assert status == 200
    ttps = {t["technique_id"]: t for t in body["ttps"]}
    # T1027 (Obfuscated Files or Information) is the most shared technique.
    assert "T1027" in ttps
    assert ttps["T1027"]["indicator_count"] >= 3
    assert ttps["T1027"]["max_confidence"] >= 70
    assert "synthetic-campaign-aurora" in ttps["T1027"]["campaigns"]
    for row in body["ttps"]:
        assert row["technique_name"]
        assert row["indicator_count"] >= 1
        assert 0 <= row["max_confidence"] <= 100
