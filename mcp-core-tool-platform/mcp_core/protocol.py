"""MCP lifecycle: initialize handshake, capability negotiation, ping."""

from .jsonrpc import INVALID_REQUEST, JsonRpcError

# Protocol versions this server speaks, newest first.
SUPPORTED_VERSIONS = ["2025-03-26", "2024-11-05"]

SERVER_INFO = {"name": "mcp-core-tool-platform", "version": "0.1.0"}


def negotiate_version(client_versions):
    """Pick the newest version both sides support, or None."""
    if isinstance(client_versions, str):
        client_versions = [client_versions]
    for version in SUPPORTED_VERSIONS:
        if version in (client_versions or []):
            return version
    return None


def server_capabilities():
    return {
        "tools": {"listChanged": True},
        "resources": {"subscribe": False, "listChanged": True},
        "prompts": {"listChanged": True},
        "logging": {},
    }


def handle_initialize(params):
    """Handle `initialize`: negotiate the version and return server info."""
    requested = params.get("protocolVersion")
    version = negotiate_version(requested)
    if version is None:
        raise JsonRpcError(
            INVALID_REQUEST,
            "Unsupported protocol version: %r (server supports %s)"
            % (requested, ", ".join(SUPPORTED_VERSIONS)),
        )
    client_info = params.get("clientInfo", {})
    if not isinstance(client_info, dict) or not client_info.get("name"):
        raise JsonRpcError(INVALID_REQUEST, "initialize requires clientInfo.name")
    return {
        "protocolVersion": version,
        "capabilities": server_capabilities(),
        "serverInfo": SERVER_INFO,
    }


def handle_ping(_params):
    return {}
