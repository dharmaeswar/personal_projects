"""Tests for the MCP server and tool registry."""

import pytest

from platform_copilot.mcp_registry import MCPRegistry


def _registry():
    registry = MCPRegistry()
    registry.register_server(
        "docs-search",
        "http",
        {"search_docs": "Search the internal docs index", "fetch_page": "Fetch one doc page"},
        owner="platform-team",
    )
    return registry


def test_registered_server_lists_its_tools():
    registry = _registry()
    assert registry.list_servers() == ["docs-search"]
    assert registry.tools_for("docs-search") == ["fetch_page", "search_docs"]
    assert registry.tools_for("unknown-server") == []


def test_duplicate_server_empty_tools_and_bad_transport_raise():
    registry = _registry()
    with pytest.raises(ValueError):
        registry.register_server("docs-search", "http", {"x": "y"}, owner="platform-team")
    with pytest.raises(ValueError):
        registry.register_server("empty", "http", {}, owner="platform-team")
    with pytest.raises(ValueError):
        registry.register_server("ws-server", "websocket", {"x": "y"}, owner="platform-team")


def test_approved_tool_call_is_allowed_and_audited():
    registry = _registry()
    decision = registry.evaluate_call("docs-search", "search_docs")
    assert decision["allowed"] is True
    assert registry.audit()[-1]["allowed"] is True


def test_unknown_server_and_tool_are_denied():
    registry = _registry()
    assert registry.evaluate_call("rogue-server", "search_docs")["allowed"] is False
    decision = registry.evaluate_call("docs-search", "delete_everything")
    assert decision["allowed"] is False
    assert "delete_everything" in decision["reason"]
    denied = registry.denied_calls()
    assert len(denied) == 2
    assert all(not entry["allowed"] for entry in denied)
