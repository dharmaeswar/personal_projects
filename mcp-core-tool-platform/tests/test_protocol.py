import pytest

from mcp_core.jsonrpc import INVALID_REQUEST, JsonRpcError
from mcp_core.protocol import (SUPPORTED_VERSIONS, handle_initialize,
                              handle_ping, negotiate_version,
                              server_capabilities)


def test_negotiate_picks_newest_supported():
    assert negotiate_version(["2024-11-05", "2025-03-26"]) == "2025-03-26"


def test_negotiate_single_string_version():
    assert negotiate_version("2025-03-26") == "2025-03-26"


def test_negotiate_none_when_no_overlap():
    assert negotiate_version(["1999-01-01"]) is None
    assert negotiate_version([]) is None
    assert negotiate_version(None) is None


def test_initialize_returns_version_and_capabilities():
    result = handle_initialize({
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "demo-client", "version": "1.0"}})
    assert result["protocolVersion"] == "2025-03-26"
    assert result["serverInfo"]["name"] == "mcp-core-tool-platform"
    assert "tools" in result["capabilities"] and "resources" in result["capabilities"]


def test_initialize_rejects_unsupported_version():
    with pytest.raises(JsonRpcError) as exc:
        handle_initialize({"protocolVersion": "1999-01-01",
                           "clientInfo": {"name": "demo", "version": "1.0"}})
    assert exc.value.code == INVALID_REQUEST


def test_initialize_requires_client_name():
    with pytest.raises(JsonRpcError):
        handle_initialize({"protocolVersion": "2025-03-26",
                           "clientInfo": {"version": "1.0"}})


def test_server_capabilities_cover_tools_resources_prompts():
    caps = server_capabilities()
    assert set(caps) >= {"tools", "resources", "prompts"}


def test_ping_returns_empty():
    assert handle_ping({}) == {}
