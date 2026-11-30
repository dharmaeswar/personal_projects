import pytest

from corp_agents.mcp_server import ToolError, ToolServer
from corp_agents.observability import TraceStore
from corp_agents.store import Store


@pytest.fixture
def tools():
    return ToolServer(Store(), TraceStore())


def test_list_tools_has_all_eight(tools):
    names = {t["name"] for t in tools.list_tools()}
    assert names == {
        "finance.get_expense", "finance.check_policy",
        "finance.budget_variance", "finance.get_invoice",
        "hr.get_employee", "hr.onboarding_status", "hr.pto_balance",
        "admin.list_pending_approvals",
    }


def test_get_expense_returns_seeded_record(tools):
    expense = tools.call("finance.get_expense", {"report_id": "X2001"})
    assert expense["employee"] == "E1001"
    assert expense["amount"] == 420.0
    assert expense["category"] == "travel"


def test_get_expense_unknown_id_raises(tools):
    with pytest.raises(ToolError, match="not found"):
        tools.call("finance.get_expense", {"report_id": "X9999"})


def test_unknown_tool_raises(tools):
    with pytest.raises(ToolError, match="unknown tool"):
        tools.call("finance.delete_everything", {})


def test_missing_argument_raises(tools):
    with pytest.raises(ToolError, match="missing required argument"):
        tools.call("finance.get_expense", {})


def test_wrong_argument_type_raises(tools):
    with pytest.raises(ToolError, match="must be str"):
        tools.call("finance.get_expense", {"report_id": 2001})


def test_unexpected_argument_raises(tools):
    with pytest.raises(ToolError, match="unexpected arguments"):
        tools.call("finance.get_expense",
                   {"report_id": "X2001", "surprise": True})


def test_policy_check_compliant_report(tools):
    result = tools.call("finance.check_policy", {"report_id": "X2001"})
    assert result["compliant"] is True
    assert result["violations"] == []
    assert result["needs_manager_approval"] is False


def test_policy_check_missing_receipt_violation(tools):
    result = tools.call("finance.check_policy", {"report_id": "X2002"})
    assert result["compliant"] is False
    assert any("receipt" in v for v in result["violations"])


def test_policy_check_over_limit_needs_manager(tools):
    result = tools.call("finance.check_policy", {"report_id": "X2003"})
    assert result["compliant"] is False
    assert result["needs_manager_approval"] is True
    assert any("1450" in v for v in result["violations"])


def test_budget_variance_math(tools):
    result = tools.call("finance.budget_variance",
                        {"dept": "finance", "month": "2026-11"})
    assert result["budget"] == 42000.0
    # finance spend: X2001 420 + X2004 180 = 600; no paid finance invoices.
    assert result["spent"] == 600.0
    assert result["remaining"] == 41400.0
    assert result["variance_pct"] < 0


def test_budget_variance_unknown_dept_raises(tools):
    with pytest.raises(ToolError, match="no budget"):
        tools.call("finance.budget_variance",
                   {"dept": "legal", "month": "2026-11"})


def test_get_invoice(tools):
    invoice = tools.call("finance.get_invoice", {"invoice_id": "INV3001"})
    assert invoice["vendor"] == "Northwind Supplies"
    assert invoice["status"] == "unpaid"


def test_get_employee_and_pto(tools):
    employee = tools.call("hr.get_employee", {"employee_id": "E1003"})
    assert employee["name"] == "Cara Lin"
    pto = tools.call("hr.pto_balance", {"employee_id": "E1003"})
    assert pto["pto_days"] == 15


def test_onboarding_status_counts_open_tasks(tools):
    status = tools.call("hr.onboarding_status", {"employee_id": "E1003"})
    assert status["total"] == 5
    assert status["done"] == 0
    assert status["complete"] is False


def test_onboarding_status_unknown_employee_raises(tools):
    with pytest.raises(ToolError, match="no onboarding plan"):
        tools.call("hr.onboarding_status", {"employee_id": "E1001"})


def test_every_call_is_traced(tools):
    traces = tools.traces
    before = len(traces.spans)
    tools.call("finance.get_expense", {"report_id": "X2001"})
    assert len(traces.spans) == before + 1
    assert traces.spans[-1]["name"] == "finance.get_expense"
    assert traces.spans[-1]["status"] == "ok"
    assert traces.spans[-1]["tokens"] > 0
