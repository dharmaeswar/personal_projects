import pytest

from workbench.retrieval import search, search_by_embedding, embed, cosine


def test_search_finds_holdings_document():
    hits = search("largest holding portfolio weight")
    assert hits, "expected at least one hit"
    assert hits[0]["passage"]["doc_id"] == "holdings-2026-q4"


def test_search_finds_risk_memo_for_duration():
    hits = search("modified duration rate rise basis points")
    assert hits
    assert hits[0]["passage"]["doc_id"] == "risk-memo-rates"


def test_search_unknown_query_returns_nothing():
    hits = search("zebra quantum banana")
    assert hits == []


def test_embedding_self_similarity_is_one():
    vec = embed("portfolio duration risk")
    assert abs(cosine(vec, vec) - 1.0) < 1e-9


def test_embedding_search_finds_rebalance_policy():
    # Distinctive query tokens: a 4-token query collides in the 64-dim hash
    # space, so the test uses the policy's own distinctive wording.
    hits = search_by_embedding("rebalance policy human approver 250000 dollars")
    assert hits
    assert hits[0]["passage"]["doc_id"] == "rebalance-policy"


def test_embedding_is_deterministic():
    assert embed("rate rise") == embed("rate rise")
    assert embed("rate rise") != embed("cash dividend")
