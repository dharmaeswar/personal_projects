"""Demo: full MCP session over the in-memory transport.

Initializes, lists tools/resources/prompts, calls repo_search, reads a
resource, renders a prompt, shows a denied call, then prints health.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp_core.cli import build_server
from mcp_core.transport import InMemoryTransport

CALLER = {"id": "demo-client",
          "scopes": ["repos:read", "issues:write", "evals:read"],
          "approved_writes": True}


def main():
    server = build_server()
    t = InMemoryTransport(server)
    print("== initialize ==")
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "demo", "version": "1.0"},
                   "caller": CALLER}}), indent=2))
    t.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    print("== tools/list ==")
    print(json.dumps(t.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}), indent=2))
    print("== tools/call repo_search ==")
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "repo_search", "arguments": {"query": "billing"}}}), indent=2))
    print("== resources/read ==")
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 4, "method": "resources/read",
        "params": {"uri": "repo://acme/billing-service/README"}}), indent=2))
    print("== prompts/get ==")
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 5, "method": "prompts/get",
        "params": {"name": "triage-issue",
                   "arguments": {"title": "Billing total off by one cent",
                                 "repo": "acme/billing-service",
                                 "labels": "bug, billing"}}}), indent=2))
    print("== denied call (no issues:write scope) ==")
    t._session.caller = {"id": "read-only-client", "scopes": ["repos:read"]}
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 6, "method": "tools/call",
        "params": {"name": "issue_create",
                   "arguments": {"owner": "acme", "repo": "billing-service",
                                 "title": "Should be denied"}}}), indent=2))
    print("== partner eval: good agent ==")
    t._session.caller = CALLER  # back to the full-scope demo client
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "partner_eval_run",
                   "arguments": {"agent": "good"}}}), indent=2))
    print("== partner eval: hallucinating agent ==")
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 8, "method": "tools/call",
        "params": {"name": "partner_eval_run",
                   "arguments": {"agent": "hallucinating"}}}), indent=2))
    print("== guardrail: path traversal denied ==")
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 9, "method": "tools/call",
        "params": {"name": "partner_guardrail_check",
                   "arguments": {"caller": CALLER, "tool": "file_read",
                                 "arguments": {"owner": "acme", "repo": "billing-service",
                                               "path": "../../etc/passwd"},
                                 "partner": "claude"}}}), indent=2))
    print("== cross app access: issue + redeem ==")
    print(json.dumps(t.send({
        "jsonrpc": "2.0", "id": 10, "method": "tools/call",
        "params": {"name": "partner_cross_app_issue",
                   "arguments": {"user_id": "demo-client",
                                 "user_scopes": ["repos:read", "issues:write"],
                                 "partner": "claude",
                                 "scopes": ["repos:read", "issues:write"],
                                 "ttl_seconds": 3600}}}), indent=2))
    print("== health ==")
    print(json.dumps(server.health(), indent=2))


if __name__ == "__main__":
    main()
