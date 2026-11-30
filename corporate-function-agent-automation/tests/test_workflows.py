import pytest

from corp_agents.mcp_server import ToolServer
from corp_agents.observability import TraceStore
from corp_agents.store import Store
from corp_agents.workflows import AgentWorkflow


@pytest.fixture
def flow():
    store = Store()
    traces = TraceStore()
    tools = ToolServer(store, traces)
    return AgentWorkflow(store, tools, traces), store


def test_compliant_expense_auto_approves(flow):
    workflow, store = flow
    result = workflow.run_expense_approval("X2001")
    assert result.status == "completed"
    assert store.expense_status["X2001"] == "approved"
    assert any(s["step"] == "auto-approve" for s in result.steps)


def test_missing_receipt_routes_to_human(flow):
    workflow, store = flow
    result = workflow.run_expense_approval("X2002")
    assert result.status == "needs_approval"
    assert store.expense_status["X2002"] == "needs_approval"
    assert len(store.approvals) == 1
    approval = next(iter(store.approvals.values()))
    assert approval["kind"] == "expense" and approval["ref"] == "X2002"
    assert approval["status"] == "pending"
    assert "receipt" in approval["reason"]


def test_over_limit_routes_to_manager(flow):
    workflow, store = flow
    result = workflow.run_expense_approval("X2003")
    assert result.status == "needs_approval"
    assert store.expense_status["X2003"] == "needs_approval"


def test_unknown_report_fails_cleanly(flow):
    workflow, _ = flow
    result = workflow.run_expense_approval("X9999")
    assert result.status == "failed"
    assert "not found" in result.detail


def test_batch_review_finds_blocking_findings(flow):
    workflow, _ = flow
    result = workflow.run_expense_review_batch(
        ["X2001", "X2002", "X2003", "X2004"])
    assert result["items_reviewed"] == 4
    assert result["passed"] is False
    # X2002 has 2 violations (missing receipt + over the $150 meals limit),
    # X2003 has 1 (over the $1,000 software limit).
    assert result["blocking"] == 3
    blocked_ids = {f["report_id"] for f in result["findings"]
                   if f["severity"] == "blocking"}
    assert blocked_ids == {"X2002", "X2003"}


def test_batch_review_all_compliant_passes(flow):
    workflow, _ = flow
    result = workflow.run_expense_review_batch(["X2001", "X2004"])
    assert result["passed"] is True
    assert result["blocking"] == 0


def test_onboarding_completes_non_it_tasks(flow):
    workflow, store = flow
    result = workflow.run_onboarding("E1003")
    # IT-owned tasks wait on human confirmation; the rest complete.
    assert result.status == "needs_approval"
    tasks = store.onboarding_tasks("E1003")
    done = {t["task"] for t in tasks if t["done"]}
    assert "Payroll setup" in done
    assert "Compliance training" in done
    assert "Buddy intro and team welcome" in done
    assert "Laptop provisioning" not in done
    assert "Systems access (email, chat, repo)" not in done
    assert len(store.approvals) == 2


def test_onboarding_already_complete_employee(flow):
    workflow, _ = flow
    result = workflow.run_onboarding("E1001")
    assert result.status == "failed"  # E1001 has no onboarding plan
    assert "no onboarding plan" in result.detail


def test_workflow_steps_are_traced(flow):
    workflow, _ = flow
    workflow.run_expense_approval("X2001")
    workflow.run_onboarding("E1003")
    names = {s["name"] for s in workflow.traces.spans}
    assert "expense-approval" in names
    assert "onboarding" in names
