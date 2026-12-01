"""Tests for service orchestration and the HTTP API."""

import json
import threading
from datetime import date
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

import pytest

from payments_ai.api import make_handler
from payments_ai.claims import Claim
from payments_ai.events import EventLog
from payments_ai.service import adjudicate_claim, process_claim
from payments_ai.store import ClaimStore


def make_claim(**overrides):
    base = dict(
        claim_id="CLM-0001", member_id="MBR-100", provider_npi="1234567890",
        payer_id="PAYER-A", procedure_code="99213", diagnosis_code="M54.5",
        place_of_service="11", billed_amount=185.00,
        service_date=date(2026, 11, 3), submitted_date=date(2026, 11, 4),
    )
    base.update(overrides)
    return Claim(**base)


def test_process_claim_end_to_end():
    store, events = ClaimStore(), EventLog()
    result = process_claim(make_claim(), store, events)
    assert result["risk_band"] == "LOW"
    assert result["evaluation"]["passed"]
    assert store.get("CLM-0001") is not None
    assert events.topic_size("claims.received.v1") == 1
    assert events.topic_size("claims.scored.v1") == 1
    assert events.topic_size("claims.explained.v1") == 1


def test_process_claim_persists_denial_risk():
    store, events = ClaimStore(), EventLog()
    result = process_claim(make_claim(), store, events)
    assert store.get("CLM-0001").denial_risk == result["denial_risk"]


def test_adjudicate_paid_and_denied():
    store, events = ClaimStore(), EventLog()
    process_claim(make_claim(claim_id="CLM-0001"), store, events)
    process_claim(make_claim(claim_id="CLM-0002"), store, events)
    paid = adjudicate_claim("CLM-0001", True, "", store, events)
    assert paid.status == "PAID" and paid.denial_reason is None
    denied = adjudicate_claim("CLM-0002", False, "Missing prior auth",
                              store, events)
    assert denied.status == "DENIED"
    assert denied.denial_reason == "Missing prior auth"
    assert events.topic_size("claims.adjudicated.v1") == 2


def test_adjudicate_missing_claim_returns_none():
    store, events = ClaimStore(), EventLog()
    assert adjudicate_claim("CLM-9999", True, "", store, events) is None


# ---- HTTP API ----

@pytest.fixture
def server():
    store, events = ClaimStore(), EventLog()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, events))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _request(base, method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(base + path, data=data, method=method,
                  headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())
    except Exception as exc:  # HTTPError carries the status + body
        body = exc.read().decode() if hasattr(exc, "read") else ""
        return getattr(exc, "code", 0), json.loads(body) if body else {}


def claim_payload(**overrides):
    base = {
        "claim_id": "CLM-0001", "member_id": "MBR-100",
        "provider_npi": "1234567890", "payer_id": "PAYER-A",
        "procedure_code": "99213", "diagnosis_code": "M54.5",
        "place_of_service": "11", "billed_amount": 185.00,
        "service_date": "2026-11-03", "submitted_date": "2026-11-04",
    }
    base.update(overrides)
    return base


def test_health_endpoint(server):
    status, body = _request(server, "GET", "/health")
    assert status == 200 and body == {"status": "ok"}


def test_create_claim_returns_201_with_score(server):
    status, body = _request(server, "POST", "/claims", claim_payload())
    assert status == 201
    assert body["risk_band"] == "LOW"
    assert body["evaluation_passed"] is True
    assert "explanation" in body


def test_create_invalid_claim_returns_422(server):
    status, body = _request(server, "POST", "/claims",
                            claim_payload(provider_npi="bad"))
    assert status == 422
    assert "error" in body


def test_get_claim_by_id(server):
    _request(server, "POST", "/claims", claim_payload())
    status, body = _request(server, "GET", "/claims/CLM-0001")
    assert status == 200
    assert body["claim_id"] == "CLM-0001"


def test_get_missing_claim_returns_404(server):
    status, body = _request(server, "GET", "/claims/CLM-9999")
    assert status == 404


def test_list_claims_by_status(server):
    _request(server, "POST", "/claims", claim_payload())
    status, body = _request(server, "GET", "/claims?status=RECEIVED")
    assert status == 200
    assert [c["claim_id"] for c in body["claims"]] == ["CLM-0001"]


def test_adjudicate_endpoint(server):
    _request(server, "POST", "/claims", claim_payload())
    status, body = _request(server, "POST", "/claims/CLM-0001/adjudicate",
                            {"approved": False,
                             "reason": "Missing prior auth"})
    assert status == 200
    assert body["status"] == "DENIED"


def test_graphql_claim_query(server):
    _request(server, "POST", "/claims", claim_payload())
    status, body = _request(
        server, "POST", "/graphql",
        {"query": '{ claim(id: "CLM-0001") { claim_id denial_risk } }'})
    assert status == 200
    assert body["data"]["claim"]["claim_id"] == "CLM-0001"
    assert body["data"]["claim"]["denial_risk"] is not None


def test_graphql_unknown_query_returns_400(server):
    status, body = _request(server, "POST", "/graphql",
                            {"query": "{ nope }"})
    assert status == 400


def test_malformed_json_returns_400(server):
    req = Request(server + "/claims", data=b"{not json", method="POST",
                  headers={"Content-Type": "application/json"})
    try:
        urlopen(req, timeout=5)
        raise AssertionError("expected HTTP 400")
    except Exception as exc:
        assert getattr(exc, "code", None) == 400
