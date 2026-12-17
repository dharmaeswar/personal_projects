import json
import urllib.error
import urllib.request

import pytest

from trust_infra.server import TrustInfraService, run


@pytest.fixture
def live():
    service = TrustInfraService()
    server, _ = run(port=0, service=service)
    port = server.server_address[1]
    yield "http://127.0.0.1:%d" % port, service
    server.shutdown()
    server.server_close()


def _req(base, method, path, payload=None, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers=headers or {})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_health_and_metrics(live):
    base, _ = live
    status, body = _req(base, "GET", "/health")
    assert status == 200 and body["status"] == "ok"
    status, body = _req(base, "GET", "/metrics")
    assert status == 200 and body["secrets"] == 0


def test_secret_create_metadata_and_rotate(live):
    base, _ = live
    status, body = _req(base, "POST", "/v1/secrets",
                        {"name": "payments/db", "value": "hunter2"})
    assert status == 201 and body["version"] == 1
    status, body = _req(base, "GET", "/v1/secrets/payments/db")
    assert status == 200 and body["version"] == 1
    assert "value" not in body  # values are never returned over GET
    status, body = _req(base, "POST", "/v1/secrets/payments/db/rotate",
                        {"value": "hunter3"})
    assert status == 200 and body["version"] == 2


def test_secret_missing_and_bad_body(live):
    base, _ = live
    status, body = _req(base, "GET", "/v1/secrets/nope")
    assert status == 404
    status, body = _req(base, "POST", "/v1/secrets", {"name": "x"})
    assert status == 400


def test_certificate_issue_and_expiring_list(live):
    base, _ = live
    status, body = _req(base, "POST", "/v1/certificates",
                        {"name": "web-tls", "subject": "web.internal",
                         "validity_days": 90})
    assert status == 201 and body["status"] == "active"
    status, body = _req(base, "GET", "/v1/certificates/web-tls")
    assert status == 200 and body["subject"] == "web.internal"
    status, body = _req(base, "GET", "/v1/certificates")
    assert status == 200 and body["expiring_soon"] == []


def test_authz_check_endpoint(live):
    base, _ = live
    status, body = _req(base, "POST", "/v1/authz/check",
                        {"service": "checkout-api", "action": "read",
                         "resource": "payments/db"})
    assert status == 200 and body["allowed"] is True
    status, body = _req(base, "POST", "/v1/authz/check",
                        {"service": "checkout-api", "action": "read",
                         "resource": "shared/admin-key"})
    assert status == 200 and body["allowed"] is False


def test_reconcile_endpoint_and_audit(live):
    base, service = live
    status, body = _req(base, "POST", "/v1/reconcile", {"claims": [
        {"name": "payments/db", "kind": "secret", "spec": {"value": "x"}},
        {"name": "web-tls", "kind": "certificate",
         "spec": {"subject": "web.internal"}},
    ]})
    assert status == 200
    assert body["metrics"]["secrets_created"] == 1
    assert body["metrics"]["certs_issued"] == 1
    status, body = _req(base, "GET", "/v1/audit")
    assert status == 200 and body["chain_ok"] is True
    assert len(body["entries"]) == 2


def test_read_secret_value_requires_policy(live):
    _, service = live
    service.create_secret("payments/db", "hunter2")
    value, decision = service.read_secret_value("checkout-api", "payments/db")
    assert value == "hunter2" and decision["allowed"] is True
    value, decision = service.read_secret_value("checkout-api", "shared/key")
    assert value is None and decision["allowed"] is False
