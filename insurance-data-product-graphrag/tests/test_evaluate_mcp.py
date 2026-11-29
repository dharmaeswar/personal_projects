"""Evaluation + MCP tools: approach comparison is deterministic; tools dispatch."""

from graphrag_product.corpus import EVAL_QUESTIONS
from graphrag_product.evaluate import APPROACHES, evaluate_all
from graphrag_product.graphrag import GraphRAG
from graphrag_product.mcp_server import TOOLS, DataProductMCPServer


def test_hybrid_beats_single_approaches_on_recall():
    rag = GraphRAG()
    rows = {r["approach"]: r for r in evaluate_all(rag)}
    assert set(rows) == set(APPROACHES)
    assert rows["hybrid"]["evidence_recall"] >= rows["graph"]["evidence_recall"]
    assert rows["hybrid"]["evidence_recall"] >= rows["vector"]["evidence_recall"]
    assert rows["hybrid"]["evidence_recall"] >= rows["rules"]["evidence_recall"]
    assert all(r["refuses_unknown"] for r in rows.values())
    assert all(r["questions"] == len(EVAL_QUESTIONS) for r in rows.values())


def test_evaluation_is_deterministic():
    rag = GraphRAG()
    assert evaluate_all(rag) == evaluate_all(rag)


def test_mcp_tools_listed_and_dispatched():
    server = DataProductMCPServer()
    assert {t["name"] for t in TOOLS} == {
        "search_products", "get_product_facts", "ask_data_product"}
    facts = server.call("get_product_facts", entity="Horizon Fixed Indexed Annuity")
    assert facts["found"] and any("has_cap_rate" in f for f in facts["facts"])
    missing = server.call("get_product_facts", entity="No Such Product")
    assert missing["found"] is False
    hits = server.call("search_products", question="surrender charge schedule annuity", k=2)
    assert len(hits) == 2
    answer = server.call("ask_data_product",
                         question="What is the cap rate on the Horizon Fixed Indexed Annuity?")
    assert not answer["refused"] and "5.25" in answer["answer"]


def test_mcp_unknown_tool_rejected():
    server = DataProductMCPServer()
    try:
        server.call("delete_everything")
    except ValueError as exc:
        assert "unknown tool" in str(exc)
    else:
        raise AssertionError("expected ValueError for unknown tool")
