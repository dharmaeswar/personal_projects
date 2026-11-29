import http.client
import json

import pytest

from connectivity.service import ConnectivityService
from connectivity.store import Store

ALL_SCOPES = ["devices:read", "devices:write", "telemetry:write",
              "logs:write", "commands:read", "commands:write"]


@pytest.fixture
def service():
    svc = ConnectivityService(store=Store(), secret="test-secret")
    svc.register_client("gateway", "gateway-secret", ALL_SCOPES)
    svc.start()
    yield svc
    svc.stop()


def _conn(service):
    return http.client.HTTPConnection("127.0.0.1", service.actual_port,
                                     timeout=10)


def _call(service, method, path, body=None, token=None, headers=None):
    hdrs = {"Content-Type": "application/json"}
    if token:
        hdrs["Authorization"] = "Bearer " + token
    if headers:
        hdrs.update(headers)
    conn = _conn(service)
    conn.request(method, path, json.dumps(body) if body is not None else None,
                 hdrs)
    resp = conn.getresponse()
    payload = json.loads(resp.read() or b"{}")
    conn.close()
    return resp.status, payload, resp.getheader("X-API-Version")


@pytest.fixture
def token(service):
    status, body, _ = _call(service, "POST", "/v1/token", {
        "client_id": "gateway", "client_secret": "gateway-secret"})
    assert status == 200, body
    return body["access_token"]


def test_health_and_metrics_need_no_auth(service):
    status, body, version = _call(service, "GET", "/health")
    assert status == 200 and body["status"] == "ok" and version == "v1"
    status, body, _ = _call(service, "GET", "/metrics")
    assert body == {"devices": 0, "telemetry_rows": 0, "log_rows": 0}


def test_bad_client_credentials_rejected(service):
    status, body, _ = _call(service, "POST", "/v1/token", {
        "client_id": "gateway", "client_secret": "wrong"})
    assert status == 401


def test_endpoints_require_bearer_token(service):
    status, body, _ = _call(service, "POST", "/v1/devices",
                            {"device_id": "DV-1"})
    assert status == 401


def test_device_register_config_telemetry_flow(service, token):
    status, device, _ = _call(service, "POST", "/v1/devices", {
        "device_id": "DV-1", "model": "da Vinci Xi", "site": "Sunnyvale"},
        token=token)
    assert status == 201 and device["device_id"] == "DV-1"

    status, cfg, _ = _call(service, "PUT", "/v1/devices/DV-1/config",
                           {"config": {"interval": 30}}, token=token)
    assert status == 200 and cfg["version"] == 1
    status, cfg, _ = _call(service, "GET", "/v1/devices/DV-1/config",
                           token=token)
    assert cfg["config"]["interval"] == 30
    status, missing, _ = _call(service, "GET", "/v1/devices/DV-9/config",
                               token=token)
    assert status == 404

    samples = [{"metric": "temp", "value": 36.4, "recorded_at": 1000}]
    status, ing, _ = _call(service, "POST", "/v1/devices/DV-1/telemetry",
                           {"samples": samples}, token=token,
                           headers={"Idempotency-Key": "k1"})
    assert ing["inserted"] == 1
    status, ing, _ = _call(service, "POST", "/v1/devices/DV-1/telemetry",
                           {"samples": samples}, token=token,
                           headers={"Idempotency-Key": "k1"})
    assert ing["inserted"] == 0 and ing["duplicates_skipped"] == 1

    status, logs, _ = _call(service, "POST", "/v1/devices/DV-1/logs",
                            {"entries": [{"level": "INFO",
                                          "message": "boot"}]}, token=token)
    assert logs["inserted"] == 1


def test_command_enqueue_list_ack(service, token):
    _call(service, "POST", "/v1/devices", {"device_id": "DV-1"},
          token=token)
    status, cmd, _ = _call(service, "POST", "/v1/devices/DV-1/commands",
                           {"command": "reboot", "payload": {"delay_s": 5}},
                           token=token)
    assert status == 201 and cmd["status"] == "pending"
    status, pending, _ = _call(service, "GET", "/v1/devices/DV-1/commands",
                               token=token)
    assert len(pending["commands"]) == 1
    status, ack, _ = _call(
        service, "POST",
        "/v1/devices/DV-1/commands/%d/ack" % cmd["id"], {}, token=token)
    assert ack["acked"] is True
    status, pending, _ = _call(service, "GET", "/v1/devices/DV-1/commands",
                               token=token)
    assert pending["commands"] == []


def test_scope_enforced_per_endpoint(service):
    # A token with only telemetry scope cannot register a device.
    limited = service.tokens.issue_token("gateway", ["telemetry:write"])
    status, body, _ = _call(service, "POST", "/v1/devices",
                            {"device_id": "DV-1"}, token=limited)
    assert status == 401


def test_unknown_route_404(service):
    status, body, _ = _call(service, "GET", "/v2/nope")
    assert status == 404
