import pytest

from workbench.agent import ApprovalStore
from workbench.tools import ToolRegistry, ToolError


def registry(scopes=None):
    return ToolRegistry(scopes or {"research.read", "portfolio.read", "risk.read", "analytics.read", "trade.propose"})


def test_unknown_tool_raises():
    with pytest.raises(ToolError, match="unknown tool"):
        registry().call("fly_to_the_moon", {})


def test_missing_required_arg_raises():
    with pytest.raises(ToolError, match="missing required argument"):
        registry().call("check_risk_limit", {})


def test_bad_enum_arg_raises():
    with pytest.raises(ToolError, match="must be one of"):
        registry().call("compute_metric", {"metric": "sharpe"})


def test_scope_denied_and_logged():
    reg = ToolRegistry({"research.read"})
    with pytest.raises(ToolError, match="scope denied"):
        reg.call("get_holdings", {})
    assert reg.audit_log[-1]["status"] == "denied"
    assert reg.audit_log[-1]["tool"] == "get_holdings"


def test_get_holdings_returns_seeded_rows():
    holdings = registry().call("get_holdings", {})
    assert len(holdings) == 12
    top = max(holdings, key=lambda h: h["weight_pct"])
    assert top["ticker"] == "NGR"
    assert top["weight_pct"] == 4.8


def test_check_risk_limit_within_limit():
    result = registry().call("check_risk_limit", {"ticker": "NGR"})
    assert result["verdict"] == "WITHIN LIMIT"
    assert result["breach"] is False


def test_check_risk_limit_unknown_ticker_raises():
    with pytest.raises(ToolError, match="unknown ticker"):
        registry().call("check_risk_limit", {"ticker": "ZZZ"})


def test_compute_duration_metric():
    result = registry().call("compute_metric", {"metric": "duration"})
    assert result["modified_duration_years"] == 5.4
    assert result["value_change_pct_per_100bp"] == -2.1


def test_propose_rebalance_creates_pending_approval():
    store = ApprovalStore()
    result = registry().call(
        "propose_rebalance", {"ticker": "NGR", "target_weight_pct": 4.0},
        approval_store=store,
    )
    assert result["needs_approval"] is True
    assert result["estimated_trade_usd"] == pytest.approx(388800.0)
    pending = store.list(status="PENDING")
    assert len(pending) == 1
    assert pending[0]["id"] == result["approval_id"]


def test_search_research_returns_cited_passages():
    hits = registry().call("search_research", {"query": "single-name limit"})
    assert hits
    assert all("doc_id" in h and "text" in h for h in hits)
