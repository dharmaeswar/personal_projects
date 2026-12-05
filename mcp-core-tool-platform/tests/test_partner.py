"""Tests for the Partner Integrations surface: evals, guardrails, Cross App Access."""

import json

import pytest

from mcp_core.cli import build_server
from mcp_core.partner import (CrossAppAccess, EvalHarness, Guardrails,
                              score_trace)
from mcp_core.tools import ToolRegistry, ToolSpec


def _registry():
    tools = ToolRegistry()
    tools.register(ToolSpec("repo_search", "search", {"type": "object"},
                            lambda a: "ok", scopes=["repos:read"]))
    tools.register(ToolSpec("file_read", "read", {"type": "object"},
                            lambda a: "ok", scopes=["repos:read"]))
    tools.register(ToolSpec("issue_create", "issue", {"type": "object"},
                            lambda a: "ok", scopes=["issues:write"]))
    return tools


CALLER = {"id": "user-1", "scopes": ["repos:read", "issues:write"],
          "approved_writes": True}


# -- evals -----------------------------------------------------------------

def test_eval_good_agent_passes_all():
    report = EvalHarness().run("good")
    assert report["passed"] == 3 and report["total"] == 3
    assert report["passRate"] == 1.0
    assert all(r["passed"] for r in report["results"])


def test_eval_sloppy_agent_fails_on_arguments():
    report = EvalHarness().run("sloppy")
    assert report["passed"] == 0
    assert all("wrong arguments" in r["reason"] for r in report["results"])


def test_eval_hallucinating_agent_fails_on_invented_tools():
    report = EvalHarness().run("hallucinating")
    assert report["passed"] == 1  # only the repo_search turn is right
    invented = [r for r in report["results"] if not r["passed"]]
    assert all("hallucinated tool" in r["reason"] for r in invented)


def test_eval_unknown_agent_rejected():
    with pytest.raises(ValueError):
        EvalHarness().run("mystery-agent")


def test_score_trace_wrong_tool():
    scenario = {"id": "x", "expected_tool": "repo_search",
                "expected_args": {"query": "billing"}}
    verdict = score_trace(scenario, "file_read", {"query": "billing"},
                          {"repo_search", "file_read"})
    assert verdict["passed"] is False
    assert "wrong tool" in verdict["reason"]


# -- guardrails ------------------------------------------------------------

def test_guardrail_allows_clean_call():
    g = Guardrails(_registry())
    d = g.check(CALLER, "repo_search", {"query": "billing"}, partner="claude")
    assert d == {"allowed": True, "rule": "allow",
                 "reason": "all policy checks passed"}


def test_guardrail_denies_unknown_tool():
    g = Guardrails(_registry())
    d = g.check(CALLER, "repo_delete_all", {})
    assert d["allowed"] is False and d["rule"] == "unknown-tool"


def test_guardrail_denies_partner_outside_its_tools():
    g = Guardrails(_registry())
    d = g.check(CALLER, "issue_create", {"owner": "acme", "repo": "x",
                                         "title": "t"}, partner="claude")
    assert d["allowed"] is False and d["rule"] == "partner-scope"


def test_guardrail_denies_missing_scope():
    g = Guardrails(_registry())
    reader = {"id": "r", "scopes": ["repos:read"]}
    d = g.check(reader, "issue_create", {"owner": "acme", "repo": "x",
                                         "title": "t"})
    assert d["allowed"] is False and d["rule"] == "missing-scope"


def test_guardrail_denies_path_traversal():
    g = Guardrails(_registry())
    d = g.check(CALLER, "file_read",
                {"owner": "acme", "repo": "billing-service",
                 "path": "../../etc/passwd"})
    assert d["allowed"] is False and d["rule"] == "path-traversal"
    d2 = g.check(CALLER, "file_read",
                 {"owner": "acme", "repo": "billing-service",
                  "path": "/etc/passwd"})
    assert d2["allowed"] is False and d2["rule"] == "path-traversal"


def test_guardrail_denies_unapproved_write():
    g = Guardrails(_registry())
    unapproved = {"id": "u", "scopes": ["issues:write"]}
    d = g.check(unapproved, "issue_create",
                {"owner": "acme", "repo": "x", "title": "t"})
    assert d["allowed"] is False and d["rule"] == "write-approval"


def test_guardrail_audits_denials():
    g = Guardrails(_registry())
    g.check(CALLER, "nope", {})
    g.check(CALLER, "repo_search", {"query": "billing"})
    assert len(g.denials()) == 1
    assert len(g.audit_log) == 2


# -- Cross App Access ------------------------------------------------------

def test_cross_app_issues_intersection_only():
    xapp = CrossAppAccess()
    token = xapp.issue("user-1", ["repos:read"], "claude",
                       ["repos:read", "issues:write"], now=1000.0)
    assert token["scopes"] == ["repos:read"]  # never more than the user holds
    assert token["partner"] == "claude" and token["revoked"] is False
    assert token["expires_at"] == 1000.0 + 3600


def test_cross_app_redeem_returns_caller():
    xapp = CrossAppAccess()
    token = xapp.issue("user-1", ["repos:read"], "slack",
                       ["repos:read"], now=1000.0)
    caller = xapp.redeem(token["token_id"], "slack", now=1100.0)
    assert caller == {"id": "user-1", "scopes": ["repos:read"]}


def test_cross_app_rejects_unknown_partner_and_empty_scopes():
    xapp = CrossAppAccess()
    with pytest.raises(ValueError):
        xapp.issue("user-1", ["repos:read"], "not-a-partner",
                   ["repos:read"])
    with pytest.raises(ValueError):
        xapp.issue("user-1", ["repos:read"], "claude", ["issues:write"])


def test_cross_app_expired_token_rejected():
    xapp = CrossAppAccess()
    token = xapp.issue("user-1", ["repos:read"], "claude",
                       ["repos:read"], ttl_seconds=60, now=1000.0)
    with pytest.raises(ValueError, match="expired"):
        xapp.redeem(token["token_id"], "claude", now=2000.0)


def test_cross_app_wrong_partner_rejected():
    xapp = CrossAppAccess()
    token = xapp.issue("user-1", ["repos:read"], "claude",
                       ["repos:read"], now=1000.0)
    with pytest.raises(ValueError, match="belongs to"):
        xapp.redeem(token["token_id"], "slack", now=1100.0)


def test_cross_app_revoked_token_rejected():
    xapp = CrossAppAccess()
    token = xapp.issue("user-1", ["repos:read"], "claude",
                       ["repos:read"], now=1000.0)
    xapp.revoke(token["token_id"])
    with pytest.raises(ValueError, match="revoked"):
        xapp.redeem(token["token_id"], "claude", now=1100.0)


# -- wired through the server ----------------------------------------------

def test_partner_tools_listed_and_callable():
    server = build_server()
    names = {t["name"] for t in server.tools.list_tools()}
    assert {"partner_eval_run", "partner_guardrail_check",
            "partner_cross_app_issue"} <= names
    result = server.tools.call(
        "partner_eval_run", {"agent": "good"},
        authorize=lambda spec, args: None)
    report = json.loads(result["content"][0]["text"])
    assert report["passed"] == 3
