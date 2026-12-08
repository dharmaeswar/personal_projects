"""Tests for the service orchestration and the HTTP API."""

import json
import threading

import pytest

from rcm_billing.api import DEFAULT_FEE_SCHEDULE, Handler, make_service
from rcm_billing.models import ClaimStatus
from rcm_billing.service import RcmBillingService

CLAIM = {
    "claim_id": "CLM-1",
    "member_id": "MBR-000123",
    "provider_id": "PROV-77",
    "payer_id": "PAYER-A",
    "service_date": "2026-11-20",
    "lines": [{"procedure_code": "99213", "units": 1, "charge_cents": 15000}],
}


def make_service():
    return RcmBillingService(fee_schedule=list(DEFAULT_FEE_SCHEDULE))


def test_submit_claim_accepted_via_bus():
    service = make_service()
    view = service.submit_claim(dict(CLAIM))
    # claim.submitted handler marks it accepted (clearinghouse ack, simulated)
    assert view["status"] == ClaimStatus.ACCEPTED.value
    assert view["member_id"] == "***0123"


def test_duplicate_submit_is_noop():
    service = make_service()
    service.submit_claim(dict(CLAIM))
    service.submit_claim(dict(CLAIM))
    assert len(service.store.claims) == 1
    assert len(service.audit.entries()) == 2  # submitted + accepted, once


def test_post_remittance_reconciles_and_updates_status():
    service = make_service()
    service.submit_claim(dict(CLAIM))
    report = service.post_remittance({"claim_id": "CLM-1", "paid_cents": 10000,
                                      "adjustment_reason": "CO-45"})
    assert report.entries[0].status == ClaimStatus.UNDERPAID
    assert service.store.claims["CLM-1"].status == ClaimStatus.UNDERPAID


def test_generate_statement_after_payment():
    service = make_service()
    service.submit_claim(dict(CLAIM))
    service.post_remittance({"claim_id": "CLM-1", "paid_cents": 10000})
    statement = service.generate_statement("CLM-1", "patient")
    assert statement["allowed_cents"] == 12500
    assert statement["patient_responsibility_cents"] == 2500


def test_generate_statement_unknown_claim():
    service = make_service()
    with pytest.raises(KeyError):
        service.generate_statement("CLM-404")


def test_invalid_claim_raises_validation_error():
    service = make_service()
    bad = dict(CLAIM, member_id="nope")
    with pytest.raises(Exception):
        service.submit_claim(bad)


# --- HTTP API, exercised over a real socket on an ephemeral port -----------

@pytest.fixture
def api_server():
    from http.server import ThreadingHTTPServer
    Handler.service = make_service()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _request(base, method, path, body=None):
    import urllib.request
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_api_health(api_server):
    status, payload = _request(api_server, "GET", "/health")
    assert status == 200
    assert payload["status"] == "ok"


def test_api_claim_round_trip(api_server):
    status, payload = _request(api_server, "POST", "/claims", dict(CLAIM))
    assert status == 201
    assert payload["status"] == "accepted"
    status, payload = _request(api_server, "GET", "/claims/CLM-1")
    assert status == 200
    assert payload["member_id"] == "***0123"


def test_api_invalid_claim_returns_422(api_server):
    status, payload = _request(api_server, "POST", "/claims", dict(CLAIM, member_id="bad"))
    assert status == 422
    assert payload["defects"]


def test_api_unknown_claim_404(api_server):
    status, _ = _request(api_server, "GET", "/claims/CLM-404")
    assert status == 404


def test_api_reconciliation_endpoint(api_server):
    _request(api_server, "POST", "/claims", dict(CLAIM))
    status, payload = _request(api_server, "POST", "/remittances",
                               {"claim_id": "CLM-1", "paid_cents": 15000})
    assert status == 201
    assert payload["total_outstanding_cents"] == 0
    status, payload = _request(api_server, "GET", "/reconciliation")
    assert status == 200
    assert payload["entries"][0]["status"] == "paid_in_full"
