"""Tests for the MCP tool server, agents, build-vs-buy, and health."""

import pytest

from bizhub import build_registry, evaluate
from bizhub.agents import InvoiceTriageAgent, OnboardingAgent
from bizhub.build_vs_buy import EvaluationError
from bizhub.mcp_server import ToolError, ToolServer
from bizhub.observability import Metrics, Tracer, health_summary
from bizhub.sync import SyncEngine


def _stack():
    registry = build_registry()
    tracer, metrics = Tracer(), Metrics()
    engine = SyncEngine(registry, tracer=tracer, metrics=metrics)
    return registry, engine, ToolServer(registry, engine, tracer=tracer)


def test_tool_list_covers_systems_and_sync():
    _, _, server = _stack()
    names = {t["name"] for t in server.list_tools()}
    assert {"systems.list", "employee.get", "candidate.get", "invoice.get",
            "sync.run_flow", "sync.dead_letter", "sync.audit"} <= names


def test_systems_list_counts():
    _, _, server = _stack()
    listed = {row["system"]: row["records"] for row in server.call_tool("systems.list", {})}
    assert listed["workday"] == 2
    assert listed["greenhouse"] == 2


def test_unknown_tool_raises():
    _, _, server = _stack()
    with pytest.raises(ToolError):
        server.call_tool("nope.tool", {})


def test_missing_required_arg_raises():
    _, _, server = _stack()
    with pytest.raises(ToolError, match="missing required argument"):
        server.call_tool("employee.get", {})


def test_tool_runs_flow_and_traces():
    registry, engine, server = _stack()
    result = server.call_tool("sync.run_flow",
                              {"flow": "hire_to_provision", "source_id": "C2001"})
    assert result["id"] == "EC2001"
    assert server.tracer.by_name("mcp.call")
    assert engine.metrics.get("sync_success") == 1


def test_tool_surfaces_flow_errors():
    _, _, server = _stack()
    with pytest.raises(Exception, match="unknown flow"):
        server.call_tool("sync.run_flow", {"flow": "nope", "source_id": "C2001"})


def test_onboarding_blocks_unhired_candidate():
    registry, engine, _ = _stack()
    agent = OnboardingAgent(registry, engine)
    result = agent.run("C2002", manager_id="E1000")
    assert result.outcome == "blocked-not-hired"


def test_onboarding_waits_for_manager_then_provisions():
    registry, engine, _ = _stack()
    registry["greenhouse"].update("C2001", {"stage": "hired"})
    agent = OnboardingAgent(registry, engine)
    first = agent.run("C2001", manager_id="E1000")
    assert first.outcome == "awaiting-manager-approval"
    assert first.approvals[0]["approver"] == "E1000"
    done = agent.complete_after_approval("C2001", manager_id="E1000")
    assert done.outcome == "provisioned"
    assert registry["workday"].get("EC2001")["name"] == "Jordan Lee"


def test_invoice_auto_approves_under_limit():
    registry, _, _ = _stack()
    agent = InvoiceTriageAgent(registry)
    result = agent.run("INV-3002")
    assert result.outcome == "auto-approved"
    assert registry["netsuite"].get("INV-3002")["status"] == "approved"


def test_invoice_routes_over_limit_to_finance():
    registry, _, _ = _stack()
    agent = InvoiceTriageAgent(registry)
    result = agent.run("INV-3001")
    assert result.outcome == "awaiting-finance-approval"
    assert result.approvals[0]["amount"] == 42000.0
    assert registry["netsuite"].get("INV-3001")["status"] == "open"


def test_build_vs_buy_picks_highest_score():
    result = evaluate("expense approvals", {
        "build": {"cost": 2, "time_to_value": 2, "fit": 5, "risk": 3},
        "configure": {"cost": 4, "time_to_value": 4, "fit": 4, "risk": 4},
        "buy": {"cost": 3, "time_to_value": 5, "fit": 3, "risk": 3},
    })
    assert result["recommendation"] == "configure"
    assert result["margin"] > 0


def test_build_vs_buy_rejects_bad_scores():
    with pytest.raises(EvaluationError):
        evaluate("x", {"build": {"cost": 9, "time_to_value": 1, "fit": 1, "risk": 1},
                       "configure": {"cost": 1, "time_to_value": 1, "fit": 1, "risk": 1},
                       "buy": {"cost": 1, "time_to_value": 1, "fit": 1, "risk": 1}})


def test_build_vs_buy_rejects_missing_option():
    with pytest.raises(EvaluationError):
        evaluate("x", {"build": {"cost": 1, "time_to_value": 1, "fit": 1, "risk": 1}})


def test_health_summary_counts_failures():
    registry, engine, _ = _stack()
    with pytest.raises(Exception, match="C9999"):
        engine.run_flow("hire_to_provision", "C9999")
    summary = health_summary(engine.tracer, engine.metrics)
    assert summary["sync_runs"] == 1
    assert summary["failed_spans"] == 1
    assert summary["error_rate"] == 1.0
