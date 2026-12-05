"""Tests for the MCP JSON-RPC 2.0 adapter over the tool registry."""
import pytest

from agent_platform.mcp import MCPServer
from agent_platform.tools import ToolRegistry


@pytest.fixture
def server():
    registry = ToolRegistry()
    registry.register_defaults()
    return MCPServer(registry)


def initialize(server, version="2025-03-26"):
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                          "params": {"protocolVersion": version,
                                     "clientInfo": {"name": "test-client", "version": "1.0"}}})


def test_initialize_negotiates_supported_version(server):
    response = initialize(server)
    assert response["result"]["protocolVersion"] == "2025-03-26"
    assert response["result"]["serverInfo"]["name"] == "enterprise-ai-agent-platform"
    assert response["result"]["capabilities"] == {"tools": {"listChanged": False}}


def test_initialize_rejects_unsupported_version(server):
    response = initialize(server, version="1999-01-01")
    assert response["error"]["code"] == -32602
    assert "unsupported protocol version" in response["error"]["message"]


def test_methods_refused_before_initialize(server):
    response = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert response["error"]["code"] == -32600


def test_ping_after_initialize(server):
    initialize(server)
    assert server.handle({"jsonrpc": "2.0", "id": 2, "method": "ping"}) == {
        "jsonrpc": "2.0", "id": 2, "result": {}}


def test_tools_list_publishes_contracts(server):
    initialize(server)
    response = server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    tools = {t["name"]: t for t in response["result"]["tools"]}
    assert set(tools) == {"search_documents", "query_holdings", "portfolio_value", "check_limit"}
    assert tools["query_holdings"]["inputSchema"]["required"] == ["ticker"]
    assert tools["portfolio_value"]["inputSchema"]["required"] == []
    assert tools["query_holdings"]["inputSchema"]["additionalProperties"] is False


def test_tools_call_executes_with_scopes(server):
    initialize(server)
    response = server.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                              "params": {"name": "query_holdings",
                                         "arguments": {"ticker": "ACME"},
                                         "scopes": ["holdings:read"]}})
    assert response["result"]["isError"] is False
    assert "ACME: 12000 shares" in response["result"]["content"][0]["text"]


def test_tools_call_denied_without_scope(server):
    initialize(server)
    response = server.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                              "params": {"name": "query_holdings",
                                         "arguments": {"ticker": "ACME"},
                                         "scopes": []}})
    assert response["error"]["code"] == -32001
    assert "lacks scopes" in response["error"]["message"]


def test_tools_call_rejects_unknown_tool_and_bad_arguments(server):
    initialize(server)
    unknown = server.handle({"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                             "params": {"name": "nope", "arguments": {}, "scopes": []}})
    assert unknown["error"]["code"] == -32602
    missing = server.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                            "params": {"name": "query_holdings", "arguments": {}, "scopes": []}})
    assert missing["error"]["code"] == -32602
    assert "missing required arguments" in missing["error"]["message"]
    extra = server.handle({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                          "params": {"name": "query_holdings",
                                     "arguments": {"ticker": "ACME", "bogus": 1},
                                     "scopes": ["holdings:read"]}})
    assert extra["error"]["code"] == -32602
    assert "unknown arguments" in extra["error"]["message"]


def test_unknown_method_returns_method_not_found(server):
    initialize(server)
    response = server.handle({"jsonrpc": "2.0", "id": 9, "method": "resources/list"})
    assert response["error"]["code"] == -32601


def test_notifications_get_no_response_and_batch_works(server):
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    response = server.handle([
        {"jsonrpc": "2.0", "id": 10, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 11, "method": "tools/list"},
    ])
    assert [r["id"] for r in response] == [10, 11]


def test_non_object_message_is_a_parse_error(server):
    response = server.handle("not json")
    assert response["error"]["code"] == -32700
