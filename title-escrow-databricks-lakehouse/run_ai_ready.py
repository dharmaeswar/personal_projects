"""End-to-end AI-ready run + MCP demo: pipeline -> embedding index -> DQ -> MCP calls.

Run from the project root:

    .venv/bin/python run_ai_ready.py

Writes everything under ``out/`` and prints the AI-ready report, then drives
the MCP server in-process through three tool calls (search, gold mart, DQ)
so the demo is reproducible without a client.
"""
from __future__ import annotations

import json
from pathlib import Path

from title_lakehouse import pipeline
from title_lakehouse.mcp_server import McpServer

ROOT = Path(__file__).resolve().parent


def main() -> dict:
    summary = pipeline.run_all(ROOT / "out")
    print(json.dumps(summary["ai_ready"], indent=2, default=str))
    server = McpServer(ROOT / "out")
    server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    demo = [
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "search_orders",
                    "arguments": {"query": "condo purchase Harris", "top_k": 3}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "get_daily_closing_volume",
                    "arguments": {"state": "TX"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "get_data_quality_report", "arguments": {}}},
    ]
    print("--- MCP demo ---")
    for req in demo:
        print(json.dumps(server.handle(req), indent=2, default=str))
    return summary


if __name__ == "__main__":
    main()
