"""End-to-end HTTP tests against a live local server."""

import json
import urllib.request
import urllib.error

import pytest

from care_ops.app import CareOpsAPI, serve


@pytest.fixture(scope="module")
def server():
    api = CareOpsAPI(":memory:")
    api.create_member({
        "name": "Seed Member", "age": 60, "plan": "HMO",
        "risk_score": 70, "conditions": ["COPD"], "enrolled_on": "2024-02-01",
    })
    httpd = serve(api, port=0)
    port = httpd.server_address[1]
    import threading

    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()


def _request(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"null")


def test_health_and_metrics(server):
    status, payload = _request(server, "GET", "/health")
    assert status == 200 and payload == {"status": "ok"}
    req = urllib.request.Request(server + "/metrics")
    with urllib.request.urlopen(req) as resp:
        text = resp.read().decode()
    assert "care_ops_members_total 1" in text
    assert 'care_ops_tasks_by_status{status="open"} 0' in text


def test_member_flow(server):
    status, payload = _request(server, "POST", "/v1/members", {
        "name": "HTTP Member", "age": 44, "plan": "PPO",
        "risk_score": 55, "conditions": [], "enrolled_on": "2025-03-01",
    })
    assert status == 201 and payload["id"] == "MBR-0002"
    status, payload = _request(server, "GET", "/v1/members/MBR-0002")
    assert status == 200 and payload["name"] == "HTTP Member"
    status, payload = _request(server, "GET", "/v1/members?plan=HMO")
    assert status == 200 and len(payload) == 1
    status, payload = _request(server, "GET", "/v1/members/MBR-9999")
    assert status == 404 and "not found" in payload["error"]
    status, payload = _request(server, "POST", "/v1/members", {"name": "Bad"})
    assert status == 400 and "error" in payload


def test_task_flow_end_to_end(server):
    status, task = _request(server, "POST", "/v1/members/MBR-0001/care-tasks", {
        "task_type": "annual-wellness-visit", "due_date": "2026-12-20",
    })
    assert status == 201 and task["status"] == "open"
    task_id = task["id"]
    status, payload = _request(server, "POST", f"/v1/care-tasks/{task_id}/complete")
    assert status == 400 and "cannot move" in payload["error"]
    status, payload = _request(server, "POST", f"/v1/care-tasks/{task_id}/start")
    assert status == 200 and payload["status"] == "in_progress"
    status, payload = _request(server, "POST", f"/v1/care-tasks/{task_id}/complete")
    assert status == 200 and payload["status"] == "completed"
    status, payload = _request(server, "GET", "/v1/members/MBR-0001/care-tasks?status=completed")
    assert status == 200 and len(payload) == 1


def test_appointment_flow(server):
    status, payload = _request(server, "POST", "/v1/members/MBR-0001/appointments", {
        "appointment_type": "telehealth", "scheduled_at": "2026-12-18T10:30:00Z",
    })
    assert status == 201 and payload["status"] == "scheduled"
    status, payload = _request(server, "GET", "/v1/members/MBR-0001/appointments")
    assert status == 200 and len(payload) == 1
    status, payload = _request(server, "POST", "/v1/members/MBR-0001/appointments", {
        "appointment_type": "telehealth", "scheduled_at": "not-a-date",
    })
    assert status == 400


def test_analytics_endpoints(server):
    status, payload = _request(server, "GET", "/v1/analytics/member-risk")
    assert status == 200
    assert payload["total_members"] == 2
    assert payload["bands"]["high"]["count"] == 1
    status, payload = _request(server, "GET", "/v1/analytics/throughput?days=3")
    assert status == 200 and payload["days"] == 3 and len(payload["series"]) == 3
    status, payload = _request(server, "GET", "/v1/analytics/overdue")
    assert status == 200 and payload["count"] == 0
    status, payload = _request(server, "GET", "/v1/analytics/throughput?days=0")
    assert status == 400


def test_unknown_route(server):
    status, payload = _request(server, "GET", "/v1/nope")
    assert status == 404
