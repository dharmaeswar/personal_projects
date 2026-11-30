import pytest

from corp_agents.mcp_server import ToolServer
from corp_agents.observability import TraceStore
from corp_agents.skills import SKILLS, SubagentRunner, expense_finding, get_skill
from corp_agents.store import Store


def test_skill_registry_has_three_packs():
    assert set(SKILLS) == {
        "finance-expense-review", "finance-budget-watch", "hr-onboarding",
    }


def test_get_skill_unknown_raises():
    with pytest.raises(KeyError, match="unknown skill"):
        get_skill("no-such-skill")


def test_skill_tool_allowlist():
    skill = get_skill("finance-expense-review")
    assert skill.allows("finance.check_policy") is True
    assert skill.allows("hr.get_employee") is False
    hr_skill = get_skill("hr-onboarding")
    assert hr_skill.allows("hr.onboarding_status") is True
    assert hr_skill.allows("finance.get_expense") is False


def test_subagent_review_passes_clean_batch():
    tools = ToolServer(Store(), TraceStore())
    runner = SubagentRunner(tools)
    result = runner.review(["X2001", "X2004"], expense_finding)
    assert result["items_reviewed"] == 2
    assert result["passed"] is True
    assert result["blocking"] == 0
    assert all(f["severity"] == "info" for f in result["findings"])


def test_subagent_review_blocks_on_violations():
    tools = ToolServer(Store(), TraceStore())
    runner = SubagentRunner(tools)
    result = runner.review(["X2002"], expense_finding)
    assert result["passed"] is False
    # X2002 breaks two policy rules: missing receipt and over the limit.
    assert result["blocking"] == 2
    assert any("receipt" in f["message"] for f in result["findings"])
