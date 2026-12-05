import json

import pytest

from mcp_core.cli import build_server
from mcp_core.transport import InMemoryTransport

CALLER = {"id": "test-client", "scopes": ["repos:read", "issues:write"]}


def _session(transport=None):
    server = build_server()
    t = InMemoryTransport(server) if transport is None else transport
    result = t.send({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "1.0"},
                   "caller": CALLER}})
    assert result["protocolVersion"] == "2025-03-26"
    t.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    return server, t


def test_full_session_flow():
    server, t = _session()
    tools = t.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert [tool["name"] for tool in tools["tools"]] == [
        "repo_search", "issue_create", "file_read",
        "partner_eval_run", "partner_guardrail_check",
        "partner_cross_app_issue"]
    result = t.send({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "repo_search", "arguments": {"query": "billing"}}})
    repos = json.loads(result["content"][0]["text"])
    assert repos[0]["name"] == "billing-service"
    assert result["isError"] is False


def test_tools_call_before_initialize_is_rejected():
    server = build_server()
    raw = server.handle_raw('{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}')
    assert json.loads(raw)["error"]["code"] == -32600


def test_unknown_method_is_method_not_found():
    server, t = _session()
    result = t.send({"jsonrpc": "2.0", "id": 9, "method": "tools/delete"})
    assert result["error"]["code"] == -32601


def test_bad_arguments_return_invalid_params():
    server, t = _session()
    result = t.send({
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "repo_search", "arguments": {"query": 42}}})
    assert result["error"]["code"] == -32602


def test_denied_call_returns_authorization_error():
    server, t = _session()
    t._session.caller = {"id": "reader", "scopes": ["repos:read"]}
    result = t.send({
        "jsonrpc": "2.0", "id": 5, "method": "tools/call",
        "params": {"name": "issue_create",
                   "arguments": {"owner": "acme", "repo": "billing-service",
                                 "title": "Denied"}}})
    assert "Authorization denied" in result["error"]["message"]
    assert server.authorizer.denials()[0]["caller"] == "reader"


def test_issue_create_writes_to_seeded_store():
    server, t = _session()
    result = t.send({
        "jsonrpc": "2.0", "id": 6, "method": "tools/call",
        "params": {"name": "issue_create",
                   "arguments": {"owner": "acme", "repo": "billing-service",
                                 "title": "Billing total off by one cent"}}})
    issue = json.loads(result["content"][0]["text"])
    assert issue["id"] == 1 and issue["state"] == "open"


def test_resource_read_and_prompt_get():
    server, t = _session()
    resource = t.send({
        "jsonrpc": "2.0", "id": 7, "method": "resources/read",
        "params": {"uri": "repo://acme/billing-service/README"}})
    assert "billing-service" in resource["contents"][0]["text"]
    prompt = t.send({
        "jsonrpc": "2.0", "id": 8, "method": "prompts/get",
        "params": {"name": "triage-issue",
                   "arguments": {"title": "Crash", "repo": "acme/billing-service"}}})
    assert "Crash" in prompt["messages"][0]["content"]["text"]


def test_sessions_are_isolated():
    server = build_server()
    t1 = InMemoryTransport(server)
    t1.send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                        "clientInfo": {"name": "a", "version": "1.0"},
                        "caller": CALLER}})
    t2 = InMemoryTransport(server)
    t2.send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                        "clientInfo": {"name": "b", "version": "1.0"},
                        "caller": CALLER}})
    assert len(server.sessions) == 2
    assert server.sessions["sess-1"].client_info["name"] == "a"
    assert server.sessions["sess-2"].client_info["name"] == "b"


def test_health_counts_calls_and_errors():
    server, t = _session()
    t.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    t.send({"jsonrpc": "2.0", "id": 3, "method": "nope"})
    health = server.health()
    assert health["calls"] >= 2 and health["errors"] >= 1
    assert health["slowestMethod"] is not None


def test_malformed_frame_returns_parse_error():
    server = build_server()
    raw = server.handle_raw('{"jsonrpc": "2.0", "method": ')
    assert json.loads(raw)["error"]["code"] == -32700


def test_batch_request_returns_batch_response():
    server, t = _session()
    raw = server.handle_raw(
        '[{"jsonrpc": "2.0", "id": 10, "method": "ping"},'
        ' {"jsonrpc": "2.0", "id": 11, "method": "tools/list"}]')
    responses = json.loads(raw)
    assert len(responses) == 2 and responses[0]["id"] == 10
