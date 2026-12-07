"""Tests for the REST API, run against a live server on an ephemeral port."""

import json
import os
import sys
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from clinical_service import store as store_mod  # noqa: E402
from clinical_service.app import serve  # noqa: E402


@pytest.fixture()
def base_url():
    conn = store_mod.connect(":memory:")
    store_mod.seed(conn)
    # One empty visit so a valid POST has somewhere to land: every seeded
    # visit already holds all three lab codes.
    conn.execute(
        "INSERT INTO visits VALUES ('V-9001', 'ST-101-S01', '2026-11-15', 6)")
    conn.commit()
    server = serve(conn, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    conn.close()


def _get(base_url, path):
    try:
        with urllib.request.urlopen(base_url + path) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _post(base_url, path, payload):
    req = urllib.request.Request(
        base_url + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_health(base_url):
    assert _get(base_url, "/health") == (200, {"status": "ok"})


def test_list_studies(base_url):
    status, body = _get(base_url, "/v1/studies")
    assert status == 200
    assert [s["study_id"] for s in body] == ["ST-101", "ST-102", "ST-103"]
    assert body[0]["therapy_area"] == "Oncology"


def test_subjects_for_study(base_url):
    status, body = _get(base_url, "/v1/studies/ST-102/subjects")
    assert status == 200
    assert len(body) == 16


def test_unknown_study_404(base_url):
    status, body = _get(base_url, "/v1/studies/ST-999/subjects")
    assert status == 404


def test_visits_for_subject(base_url):
    status, body = _get(base_url, "/v1/subjects/ST-102-S01/visits")
    assert status == 200
    assert len(body) == 5


def test_labs_for_visit(base_url):
    status, body = _get(base_url, "/v1/visits/V-0001/labs")
    assert status == 200
    assert len(body) == 3


def test_lab_summary(base_url):
    status, body = _get(base_url, "/v1/studies/ST-101/lab-summary")
    assert status == 200
    assert set(body) == {"HGB", "ALT", "CREAT"}
    assert all(entry["n"] == 80 for entry in body.values())


def test_post_valid_lab(base_url):
    status, body = _post(base_url, "/v1/labs",
                         {"visit_id": "V-9001", "lab_code": "HGB", "value": 12.0})
    assert status == 201
    assert body == {"status": "inserted"}
    status, labs = _get(base_url, "/v1/visits/V-9001/labs")
    assert [lab["lab_code"] for lab in labs] == ["HGB"]


def test_post_duplicate_lab(base_url):
    status, body = _post(base_url, "/v1/labs",
                         {"visit_id": "V-0001", "lab_code": "HGB", "value": 12.0})
    assert status == 400
    assert body["rule"] == "duplicate_visit"


def test_post_invalid_lab_quarantined(base_url):
    status, body = _post(base_url, "/v1/labs",
                         {"visit_id": "V-0001", "lab_code": "HGB", "value": -2.0})
    assert status == 400
    assert body["rule"] == "negative_value"


def test_post_unknown_visit(base_url):
    status, body = _post(base_url, "/v1/labs",
                         {"visit_id": "V-9999", "lab_code": "ALT", "value": 22.0})
    assert status == 400
    assert body["rule"] == "missing_subject"


def test_unknown_route_404(base_url):
    status, _ = _get(base_url, "/v1/nope")
    assert status == 404
