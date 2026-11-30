import pytest
from fastapi.testclient import TestClient

from corp_agents.service import create_app
from corp_agents.store import Store


@pytest.fixture
def client():
    return TestClient(create_app(Store()))


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_list_tools_endpoint(client):
    response = client.get("/tools")
    assert response.status_code == 200
    names = {t["name"] for t in response.json()["tools"]}
    assert "finance.check_policy" in names
    assert "hr.onboarding_status" in names


def test_list_workflows_endpoint(client):
    response = client.get("/workflows")
    assert response.status_code == 200
    names = {w["name"] for w in response.json()["workflows"]}
    assert names == {"expense-approval", "expense-review-batch", "onboarding"}


def test_call_tool_endpoint(client):
    response = client.post("/tools/finance.get_expense",
                           json={"args": {"report_id": "X2001"}})
    assert response.status_code == 200
    assert response.json()["amount"] == 420.0


def test_call_tool_bad_args_returns_400(client):
    response = client.post("/tools/finance.get_expense", json={"args": {}})
    assert response.status_code == 400


def test_call_unknown_tool_returns_400(client):
    response = client.post("/tools/finance.nope", json={"args": {}})
    assert response.status_code == 400


def test_expense_workflow_endpoint_approves(client):
    response = client.post("/workflows/expense-approval/run",
                           json={"report_id": "X2001"})
    assert response.status_code == 200
    assert response.json()["status"] == "completed"


def test_expense_workflow_endpoint_routes_violation(client):
    response = client.post("/workflows/expense-approval/run",
                           json={"report_id": "X2002"})
    assert response.status_code == 200
    assert response.json()["status"] == "needs_approval"


def test_batch_review_endpoint(client):
    response = client.post("/workflows/expense-review-batch/run",
                           json={"report_ids": ["X2001", "X2002"]})
    assert response.status_code == 200
    body = response.json()
    assert body["items_reviewed"] == 2
    assert body["passed"] is False


def test_batch_review_empty_returns_400(client):
    response = client.post("/workflows/expense-review-batch/run",
                           json={"report_ids": []})
    assert response.status_code == 400


def test_onboarding_endpoint(client):
    response = client.post("/workflows/onboarding/run",
                           json={"employee_id": "E1003"})
    assert response.status_code == 200
    assert response.json()["status"] == "needs_approval"


def test_admin_approval_decision_flow(client):
    client.post("/workflows/expense-approval/run", json={"report_id": "X2002"})
    pending = client.get("/admin/approvals").json()
    assert pending["count"] == 1
    approval_id = pending["pending"][0]["id"]
    response = client.post(f"/admin/approvals/{approval_id}/decision",
                           json={"decision": "approved"})
    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert client.get("/admin/approvals").json()["count"] == 0


def test_admin_decision_bad_value_returns_400(client):
    client.post("/workflows/expense-approval/run", json={"report_id": "X2002"})
    approval_id = client.get("/admin/approvals").json()["pending"][0]["id"]
    response = client.post(f"/admin/approvals/{approval_id}/decision",
                           json={"decision": "maybe"})
    assert response.status_code == 400


def test_admin_decision_unknown_id_returns_404(client):
    response = client.post("/admin/approvals/A9999/decision",
                           json={"decision": "approved"})
    assert response.status_code == 404


def test_admin_traces_and_audit_endpoints(client):
    client.post("/workflows/expense-approval/run", json={"report_id": "X2001"})
    traces = client.get("/admin/traces").json()
    assert traces["summary"]["total_spans"] >= 2
    audit = client.get("/admin/audit").json()
    assert any(e["action"] == "expense_approved" for e in audit["audit"])
