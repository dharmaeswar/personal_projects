"""Tests for the grounded RAG assistant (AbbVie R00154755 update)."""

import pytest

from trading_workbench.assistant import Assistant, Retriever, build_prompt
from trading_workbench.store import Store


def test_retrieval_ranks_orders_doc_first():
    hits = Retriever().search("how do limit orders fill at the mid")
    assert hits and hits[0]["id"] == "doc-orders"


def test_answer_is_cited_and_extractive():
    result = Assistant(store=Store()).ask("How do limit orders fill?")
    assert result["abstained"] is False
    assert "doc-orders" in result["citations"]
    assert "[doc-orders]" in result["answer"]


def test_abstains_without_relevant_passage():
    result = Assistant(store=Store()).ask("zebra quantum banana smoothie")
    assert result["abstained"] is True
    assert result["citations"] == []


def test_tool_use_latest_quote_for_named_symbol():
    result = Assistant(store=Store()).ask("What is the latest AAPL quote?")
    assert result["tool_result"]["tool"] == "latest_quote"
    assert result["tool_result"]["symbol"] == "AAPL"
    assert "tool:latest_quote" in result["citations"]


def test_no_tool_call_without_symbol():
    result = Assistant(store=Store()).ask("How is the audit trail verified?")
    assert result["tool_result"] is None
    assert "doc-audit" in result["citations"]


def test_memory_is_bounded_and_carries_cited_facts():
    assistant = Assistant(store=Store(), memory_turns=2)
    for q in ("How do orders fill?", "What data quality checks run?",
              "How are positions computed?"):
        assistant.ask(q)
    assert len(assistant.memory) == 2
    prompt = build_prompt("follow up?", [], tuple(assistant.memory))
    assert "Earlier cited fact:" in prompt


def test_prompt_requires_citations_and_abstention():
    prompt = build_prompt("q?", [{"id": "doc-x", "text": "body"}])
    assert "Cite every claim" in prompt and "[doc-x] body" in prompt


def test_empty_question_rejected():
    with pytest.raises(ValueError):
        Assistant(store=Store()).ask("   ")
