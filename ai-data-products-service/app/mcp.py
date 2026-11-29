"""MCP-style tool server over JSON-RPC 2.0.

Implements the three methods an agent client needs — ``initialize``,
``tools/list`` and ``tools/call`` — with the same Pydantic-validated inputs
the REST API uses, so agents and humans always read the same governed data.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .lineage import provenance
from .store import load_mart_or_seed


class ToolCallParams(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


TOOLS = [
    {
        "name": "get_contract_summary",
        "description": (
            "Return one annuity contract with its provenance "
            "(source system, model version, as-of date)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"contract_id": {"type": "string"}},
            "required": ["contract_id"],
        },
    },
    {
        "name": "list_contracts_by_product",
        "description": (
            "List governed annuity contracts, optionally filtered by "
            "product type (fixed_annuity, variable_annuity, indexed_annuity)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"product_type": {"type": "string"}},
            "required": [],
        },
    },
]


def _error(request_id, code: int, message: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _result(request_id, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _call_tool(name: str, arguments: dict) -> dict:
    contracts = load_mart_or_seed()
    if name == "get_contract_summary":
        contract_id = arguments.get("contract_id")
        for contract in contracts:
            if contract.contract_id == contract_id:
                return {
                    "content": [
                        {
                            "type": "text",
                            "text": contract.model_dump_json(),
                        },
                        {
                            "type": "text",
                            "text": provenance().model_dump_json(),
                        },
                    ],
                    "isError": False,
                }
        return {
            "content": [
                {"type": "text", "text": f"Unknown contract {contract_id}"}
            ],
            "isError": True,
        }
    if name == "list_contracts_by_product":
        product_type = arguments.get("product_type")
        rows = [
            c for c in contracts
            if product_type is None or c.product_type == product_type
        ]
        return {
            "content": [
                {
                    "type": "text",
                    "text": f"{len(rows)} contract(s) for "
                    f"product_type={product_type or 'all'}",
                },
                {
                    "type": "text",
                    "text": "[" + ",".join(c.model_dump_json() for c in rows) + "]",
                },
            ],
            "isError": False,
        }
    return {
        "content": [{"type": "text", "text": f"Unknown tool {name}"}],
        "isError": True,
    }


def handle_mcp_request(payload: dict) -> dict:
    """Dispatch one JSON-RPC 2.0 request and return its response object."""
    request_id = payload.get("id")
    method = payload.get("method")
    if payload.get("jsonrpc") != "2.0" or not method:
        return _error(request_id, -32600, "Invalid Request: expected JSON-RPC 2.0")
    if method == "initialize":
        return _result(request_id, {
            "protocolVersion": "2024-11-05",
            "serverInfo": {
                "name": "ai-data-products-service",
                "version": "0.1.0",
            },
            "capabilities": {"tools": {}},
        })
    if method == "tools/list":
        return _result(request_id, {"tools": TOOLS})
    if method == "tools/call":
        try:
            params = ToolCallParams(**(payload.get("params") or {}))
        except Exception as exc:  # invalid params shape
            return _error(request_id, -32602, f"Invalid params: {exc}")
        return _result(request_id, _call_tool(params.name, params.arguments))
    return _error(request_id, -32601, f"Method not found: {method}")
