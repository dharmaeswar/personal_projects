import json
import threading
import urllib.request
import urllib.error

import pytest

from sales_ops.api import SalesOpsApi, create_server


@pytest.fixture()
def live():
    service = SalesOpsApi()
    server, _ = create_server(service)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield base, service
    server.shutdown()
    server.server_close()


def _call(base, method, path, body=None, headers=None):
    req = urllib.request.Request(
        base + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_health(live):
    base, _ = live
    status, payload = _call(base, "GET", "/health")
    assert status == 200 and payload["status"] == "ok"


def test_full_flow_create_transition_quote(live):
    base, _ = live
    status, payload = _call(base, "POST", "/v1/accounts", {
        "name": "Acme Health", "industry": "Health benefits", "state": "CT",
        "segment": "enterprise", "owner_email": "ops@example.com"})
    assert status == 201
    acc_id = payload["account"]["id"]

    status, payload = _call(base, "POST", "/v1/opportunities", {
        "account_id": acc_id, "name": "Acme renewal", "stage": "prospecting",
        "amount": "120000", "close_date": "2027-02-01",
        "owner_email": "ops@example.com"})
    assert status == 201
    opp_id = payload["opportunity"]["id"]

    status, payload = _call(base, "POST", f"/v1/opportunities/{opp_id}/transition",
                            {"stage": "qualification", "actor": "rep@example.com"})
    assert status == 200 and payload["opportunity"]["stage"] == "qualification"

    status, payload = _call(base, "POST", f"/v1/opportunities/{opp_id}/quote", {
        "lines": [{"description": "Licences", "quantity": 10, "unit_price": "1200"}]})
    assert status == 201
    assert payload["quote"]["status"] == "validated"
    assert payload["quote"]["total"] == "12000"

    status, payload = _call(base, "GET", f"/v1/opportunities/{opp_id}/next-best-action")
    assert status == 200
    assert payload["next_best_action"]["opportunity_id"] == opp_id


def test_bad_transition_returns_400(live):
    base, _ = live
    _, payload = _call(base, "POST", "/v1/accounts", {
        "name": "Beta", "industry": "H", "state": "CT", "segment": "smb",
        "owner_email": "o@e.com"})
    acc_id = payload["account"]["id"]
    _, payload = _call(base, "POST", "/v1/opportunities", {
        "account_id": acc_id, "name": "Beta deal", "stage": "prospecting",
        "amount": "1000", "close_date": "2027-01-01", "owner_email": "o@e.com"})
    opp_id = payload["opportunity"]["id"]
    status, payload = _call(base, "POST", f"/v1/opportunities/{opp_id}/transition",
                            {"stage": "negotiation", "actor": "x"})
    assert status == 400
    assert "cannot move" in payload["error"]


def test_idempotency_key_replays_original_account(live):
    base, _ = live
    headers = {"Idempotency-Key": "acct-1"}
    body = {"name": "Gamma", "industry": "H", "state": "CT", "segment": "smb",
            "owner_email": "o@e.com"}
    status1, payload1 = _call(base, "POST", "/v1/accounts", body, headers)
    status2, payload2 = _call(base, "POST", "/v1/accounts", body, headers)
    assert status1 == status2 == 201
    assert payload1["account"]["id"] == payload2["account"]["id"]
    status, payload = _call(base, "GET", "/v1/accounts")
    assert len(payload["accounts"]) == 1  # no duplicate was created


def test_sync_endpoint_ingests_and_reports(live):
    base, _ = live
    status, payload = _call(base, "POST", "/v1/sync", {
        "owner_email": "ops@example.com",
        "records": [
            {"external_id": "E1", "account_name": "Delta", "name": "Delta deal",
             "stage": "prospecting", "amount": "5000", "close_date": "2027-01-20"},
            {"external_id": "E2", "account_name": "Delta", "name": "Bad deal",
             "stage": "nope", "amount": "5", "close_date": "2027-01-20"},
        ]})
    assert status == 200
    assert payload["sync"]["created"] == 1
    assert len(payload["sync"]["errors"]) == 1


def test_unknown_route_and_unknown_account(live):
    base, _ = live
    status, _ = _call(base, "GET", "/v1/nope")
    assert status == 404
    status, payload = _call(base, "GET", "/v1/accounts/ACC-9999")
    assert status == 404
