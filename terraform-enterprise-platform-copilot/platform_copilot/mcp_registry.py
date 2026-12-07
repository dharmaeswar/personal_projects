"""MCP (Model Context Protocol) server and tool registry.

Copilot agents and other AI developer tools reach enterprise systems
through MCP servers. The platform team keeps a registry of approved
servers and the tools each one exposes, and every tool call is
checked against the registry before it runs: unknown servers and
unapproved tools are denied, and every decision is written to an
audit log. All data is local and synthetic; no real MCP server is
contacted.
"""

from __future__ import annotations

# Transports the platform allows an MCP server to use.
ALLOWED_TRANSPORTS = ("stdio", "http")


class MCPRegistry:
    """Approved MCP servers, their tools, and an audit log of decisions."""

    def __init__(self):
        # server name -> {"transport": ..., "tools": {tool: description}, "owner": ...}
        self._servers = {}
        # [{"server": ..., "tool": ..., "allowed": bool, "reason": ...}]
        self._audit = []

    def register_server(self, name, transport, tools, owner):
        """Register an MCP server with its tools.

        ``tools`` maps a tool name to a one-line description. The
        transport must be one of :data:`ALLOWED_TRANSPORTS`.
        """
        if transport not in ALLOWED_TRANSPORTS:
            raise ValueError(f"transport not allowed: {transport!r}")
        if name in self._servers:
            raise ValueError(f"MCP server already registered: {name!r}")
        if not tools:
            raise ValueError("an MCP server must expose at least one tool")
        self._servers[name] = {
            "transport": transport,
            "tools": dict(tools),
            "owner": owner,
        }

    def list_servers(self):
        """Return the registered server names, sorted."""
        return sorted(self._servers)

    def tools_for(self, server):
        """Return the tool names a server exposes, sorted; [] when unknown."""
        entry = self._servers.get(server)
        return sorted(entry["tools"]) if entry else []

    def evaluate_call(self, server, tool):
        """Decide whether a tool call is allowed.

        Returns {"allowed": bool, "reason": str} and appends the
        decision to the audit log. Unknown servers and unregistered
        tools are denied; only a tool listed on a registered server
        is allowed.
        """
        entry = self._servers.get(server)
        if entry is None:
            decision = {"allowed": False, "reason": f"unknown MCP server: {server}"}
        elif tool not in entry["tools"]:
            decision = {
                "allowed": False,
                "reason": f"tool {tool!r} is not registered on server {server!r}",
            }
        else:
            decision = {"allowed": True, "reason": f"{tool} is approved on {server}"}
        self._audit.append({"server": server, "tool": tool, **decision})
        return decision

    def audit(self):
        """Return a copy of the tool-call decision log."""
        return [dict(entry) for entry in self._audit]

    def denied_calls(self):
        """Return only the denied decisions from the audit log."""
        return [entry for entry in self._audit if not entry["allowed"]]
