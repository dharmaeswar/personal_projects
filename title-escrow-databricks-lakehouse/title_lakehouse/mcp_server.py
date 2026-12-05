"""MCP server exposing the lakehouse to LLM-powered tools (std lib only).

Implements the Model Context Protocol surface the Greystar D2AI team asks
for: a JSON-RPC 2.0 server over stdio with the ``initialize`` handshake,
``tools/list`` and ``tools/call``. Tools read only the certified gold tables,
the embedding index and the DQ report produced by the pipeline -- an AI agent
never touches bronze or raw PII. Arguments are validated against each tool's
JSON Schema before any handler runs; bad calls fail with the typed JSON-RPC
error code, never a crash.

Tools:
- ``search_orders`` -- embedding-similarity search over current title orders.
- ``get_daily_closing_volume`` -- gold closing-volume mart, optional filters.
- ``get_data_quality_report`` -- the latest DQ framework verdict.
- ``get_order_lineage`` -- table-level lineage entries for an order's tables.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from . import embeddings as emb
from .delta import DeltaTable

PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "title-escrow-lakehouse-mcp", "version": "0.2.0"}

TOOLS = [
    {"name": "search_orders",
     "description": "Search current title orders by meaning using the embedding index.",
     "inputSchema": {"type": "object",
                     "properties": {"query": {"type": "string"},
                                    "top_k": {"type": "integer", "minimum": 1, "maximum": 10}},
                     "required": ["query"], "additionalProperties": False}},
    {"name": "get_daily_closing_volume",
     "description": "Gold daily closing volume, optionally filtered by state or product_type.",
     "inputSchema": {"type": "object",
                     "properties": {"state": {"type": "string"},
                                    "product_type": {"type": "string"}},
                     "required": [], "additionalProperties": False}},
    {"name": "get_data_quality_report",
     "description": "Latest data-quality framework verdict for the lakehouse.",
     "inputSchema": {"type": "object", "properties": {},
                     "required": [], "additionalProperties": False}},
    {"name": "get_order_lineage",
     "description": "Table-level lineage entries showing how an order's data flowed.",
     "inputSchema": {"type": "object",
                     "properties": {"order_id": {"type": "string"}},
                     "required": ["order_id"], "additionalProperties": False}},
]

_ERRORS = {"parse": -32700, "invalid_request": -32600, "method_not_found": -32601,
           "invalid_params": -32602, "internal": -32603}


class McpServer:
    """Stateful handler: one instance serves one stdio session."""

    def __init__(self, out_dir: Path | str):
        self.out_dir = Path(out_dir)
        self.initialized = False

    # -- JSON-RPC plumbing -------------------------------------------------
    def _error(self, req_id, code_key: str, message: str) -> dict:
        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": _ERRORS[code_key], "message": message}}

    def _ok(self, req_id, result) -> dict:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def handle(self, request: dict) -> dict | None:
        """Handle one parsed JSON-RPC message. Returns None for notifications."""
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return self._error(request.get("id") if isinstance(request, dict) else None,
                               "invalid_request", "expected a JSON-RPC 2.0 object")
        method = request.get("method")
        req_id = request.get("id")
        params = request.get("params") or {}
        if not isinstance(params, dict):
            return self._error(req_id, "invalid_params", "params must be an object")
        if method == "initialize":
            self.initialized = True
            return self._ok(req_id, {"protocolVersion": PROTOCOL_VERSION,
                                     "capabilities": {"tools": {}},
                                     "serverInfo": SERVER_INFO})
        if method == "notifications/initialized":
            return None
        if method == "ping":
            return self._ok(req_id, {})
        if not self.initialized:
            return self._error(req_id, "invalid_request",
                               "initialize first: server refuses methods before handshake")
        if method == "tools/list":
            return self._ok(req_id, {"tools": TOOLS})
        if method == "tools/call":
            return self._call_tool(req_id, params)
        if method in ("shutdown", "notifications/exit"):
            return self._ok(req_id, {}) if req_id is not None else None
        return self._error(req_id, "method_not_found", f"unknown method: {method}")

    # -- tools -------------------------------------------------------------
    def _validate(self, tool: dict, args: dict) -> str | None:
        schema = tool["inputSchema"]
        for key in args:
            if key not in schema["properties"]:
                return f"unknown argument: {key}"
        for key in schema.get("required", []):
            if key not in args:
                return f"missing required argument: {key}"
        for key, spec in schema["properties"].items():
            if key in args:
                want = spec["type"]
                got = args[key]
                if want == "string" and not isinstance(got, str):
                    return f"argument {key} must be a string"
                if want == "integer" and not isinstance(got, int):
                    return f"argument {key} must be an integer"
                if want == "integer" and isinstance(got, int):
                    if "minimum" in spec and got < spec["minimum"]:
                        return f"argument {key} below minimum {spec['minimum']}"
                    if "maximum" in spec and got > spec["maximum"]:
                        return f"argument {key} above maximum {spec['maximum']}"
        return None

    def _call_tool(self, req_id, params: dict) -> dict:
        name = params.get("name")
        args = params.get("arguments") or {}
        tool = next((t for t in TOOLS if t["name"] == name), None)
        if tool is None:
            return self._error(req_id, "invalid_params", f"unknown tool: {name}")
        if not isinstance(args, dict):
            return self._error(req_id, "invalid_params", "arguments must be an object")
        problem = self._validate(tool, args)
        if problem:
            return self._error(req_id, "invalid_params", problem)
        try:
            content = getattr(self, f"_tool_{name}")(args)
        except Exception as exc:  # noqa: BLE001 - typed error, never a crash
            return self._error(req_id, "internal", f"tool {name} failed: {exc}")
        return self._ok(req_id, {"content": [{"type": "text",
                                              "text": json.dumps(content, default=str)}]})

    def _gold(self, table: str) -> pd.DataFrame:
        return DeltaTable(self.out_dir / "gold" / table).read()

    def _tool_search_orders(self, args: dict) -> dict:
        index = emb.load_index(self.out_dir / "gold")
        return {"results": emb.search(index, args["query"], args.get("top_k", 5))}

    def _tool_get_daily_closing_volume(self, args: dict) -> dict:
        df = self._gold("daily_closing_volume")
        if "state" in args:
            df = df[df["state"] == args["state"]]
        if "product_type" in args:
            df = df[df["product_type"] == args["product_type"]]
        return {"rows": len(df), "data": df.to_dict(orient="records")}

    def _tool_get_data_quality_report(self, args: dict) -> dict:
        report_path = self.out_dir / "ai_ready_report.json"
        if not report_path.exists():
            return {"overall": "unknown", "detail": "no ai_ready_report.json: run the pipeline first"}
        return json.loads(report_path.read_text())["data_quality"]

    def _tool_get_order_lineage(self, args: dict) -> dict:
        path = self.out_dir / "lineage.jsonl"
        entries = []
        if path.exists():
            entries = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        return {"order_id": args["order_id"],
                "note": "lineage is recorded per table, not per order; these are the table hops an order's data took",
                "entries": entries}


def serve(out_dir: Path | str) -> None:
    """Serve JSON-RPC 2.0 requests from stdin, one per line, to stdout."""
    server = McpServer(out_dir)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None,
                              "error": {"code": _ERRORS["parse"], "message": "parse error"}}),
                  flush=True)
            continue
        response = server.handle(request)
        if response is not None:
            print(json.dumps(response, default=str), flush=True)
