"""Tests for the AI-ready layer: embedding index, DQ framework, MCP server."""
from __future__ import annotations

import json
import math

import pandas as pd
import pytest

from title_lakehouse import data_quality as dq
from title_lakehouse import embeddings as emb
from title_lakehouse.delta import DeltaTable
from title_lakehouse.mcp_server import McpServer


def test_embedding_index_unit_vectors_and_self_search(run):
    out = run["out"]
    report = json.loads((out / "ai_ready_report.json").read_text())
    assert report["embedding_index"]["rows"] == 65
    assert report["embedding_index"]["width"] == 64
    index = emb.load_index(out / "gold")
    assert len(index) == 65
    for vec in index["vector"]:
        norm = math.sqrt(sum(v * v for v in vec))
        assert norm == pytest.approx(1.0, abs=1e-5)
    # An order's own text must rank itself first.
    first = index.iloc[0]
    query = f"{first['parcel_id']} title order {first['order_id']}"
    top = emb.search(index, query, top_k=3)
    assert top[0]["order_id"] == first["order_id"]
    assert top[0]["score"] > 0.5


def test_search_returns_top_k_ordered(run):
    index = emb.load_index(run["out"] / "gold")
    top = emb.search(index, "condo purchase Harris", top_k=3)
    assert len(top) == 3
    scores = [r["score"] for r in top]
    assert scores == sorted(scores, reverse=True)
    assert all(0.0 <= s <= 1.0 for s in scores)


def test_dq_all_pass_on_seeded_run(run):
    report = json.loads((run["out"] / "ai_ready_report.json").read_text())
    dq_report = report["data_quality"]
    assert dq_report["overall"] == "pass"
    assert dq_report["failed"] == 0
    assert dq_report["passed"] == 7
    names = {c["check"] for c in dq_report["checks"]}
    assert "reconciliation.gold_to_silver_loan_total" in names
    assert "anomaly.title_defect_rate" in names


def test_dq_catches_duplicate_order_id(run):
    summary = run["summary"]
    out = run["out"]
    dim = DeltaTable(out / "silver" / "dim_title_order").read()
    current = dim[dim["_is_current"] == 1].copy()
    tampered = pd.concat([current, current.iloc[[0]]], ignore_index=True)
    escrow = DeltaTable(out / "silver" / "fact_escrow").read()
    parcels = pd.read_parquet(out / "bronze" / "parcels" / "arrival_date=2026-11-16" / "parcels_day1.parquet")
    result = dq.run_checks(tampered, escrow, parcels, summary["gold"])
    assert result["overall"] == "fail"
    failed = {c["check"] for c in result["checks"] if c["status"] == "fail"}
    assert "uniqueness.order_id" in failed


def _server(run):
    server = McpServer(run["out"])
    server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    return server


def test_mcp_refuses_calls_before_initialize(run):
    server = McpServer(run["out"])
    resp = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert resp["error"]["code"] == -32600


def test_mcp_tools_list_and_search(run):
    server = _server(run)
    listed = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert names == {"search_orders", "get_daily_closing_volume",
                     "get_data_quality_report", "get_order_lineage"}
    resp = server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                          "params": {"name": "search_orders",
                                     "arguments": {"query": "refinance condo", "top_k": 2}}})
    content = json.loads(resp["result"]["content"][0]["text"])
    assert len(content["results"]) == 2


def test_mcp_bad_args_rejected_with_typed_error(run):
    server = _server(run)
    resp = server.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                          "params": {"name": "search_orders", "arguments": {}}})
    assert resp["error"]["code"] == -32602
    resp = server.handle({"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                          "params": {"name": "no_such_tool", "arguments": {}}})
    assert resp["error"]["code"] == -32602
    resp = server.handle({"jsonrpc": "2.0", "id": 6, "method": "bogus/method", "params": {}})
    assert resp["error"]["code"] == -32601


def test_mcp_gold_and_dq_tools(run):
    server = _server(run)
    resp = server.handle({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                          "params": {"name": "get_daily_closing_volume",
                                     "arguments": {"state": "TX"}}})
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["rows"] > 0
    assert all(r["state"] == "TX" for r in content["data"])
    resp = server.handle({"jsonrpc": "2.0", "id": 8, "method": "tools/call",
                          "params": {"name": "get_data_quality_report", "arguments": {}}})
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["overall"] == "pass"
    resp = server.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                          "params": {"name": "get_order_lineage",
                                     "arguments": {"order_id": "T-10001"}}})
    content = json.loads(resp["result"]["content"][0]["text"])
    assert content["order_id"] == "T-10001"
    assert len(content["entries"]) >= 2
