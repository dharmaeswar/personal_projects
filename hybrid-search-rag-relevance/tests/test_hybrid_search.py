"""Tests for the hybrid search + RAG relevance project.

All expectations are hand-computed or derived from the seeded corpus, so
the suite is deterministic: same seed, same corpus, same numbers every run.
"""
from __future__ import annotations

import math

import pytest

from hybrid_search.corpus import build_corpus, build_queries, tokenize
from hybrid_search.mcp_tools import call_tool, list_tools
from hybrid_search.pipeline import (
    chunk_document,
    run_pipeline,
    validate_documents,
)
from hybrid_search.rag import answer_question
from hybrid_search.rerank import (
    evaluate,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    rerank,
)
from hybrid_search.retrieval import (
    BM25Index,
    HybridSearch,
    TfidfVectorIndex,
    reciprocal_rank_fusion,
)
from hybrid_search.retrieval import ScoredDoc
from hybrid_search.corpus import Document


@pytest.fixture(scope="module")
def docs():
    return build_corpus()


@pytest.fixture(scope="module")
def queries():
    return build_queries()


@pytest.fixture(scope="module")
def search(docs):
    return HybridSearch(docs)


# --- corpus / tokenize -------------------------------------------------------

def test_tokenize_lowercases_and_strips_punctuation():
    assert tokenize("VPN Setup: Remote-Employees!") == ["vpn", "setup", "remote", "employees"]


def test_corpus_has_twelve_docs_and_six_queries(docs, queries):
    assert len(docs) == 12
    assert len(queries) == 6
    assert len({d.doc_id for d in docs}) == 12


# --- BM25 --------------------------------------------------------------------

def test_bm25_ranks_vpn_setup_first_for_vpn_query(search):
    top = search.bm25.search("how do I set up VPN on my laptop", top_k=3)
    assert top[0].doc.doc_id == "KB-101"


def test_bm25_scores_are_non_negative_and_sorted(search):
    results = search.bm25.search("kubernetes deploy service", top_k=5)
    scores = [s.score for s in results]
    assert all(s >= 0 for s in scores)
    assert scores == sorted(scores, reverse=True)


def test_bm25_unknown_terms_score_zero(search):
    results = search.bm25.search("zzzzqqqq unknownterm", top_k=12)
    assert all(s.score == 0.0 for s in results)


# --- TF-IDF vector -----------------------------------------------------------

def test_vector_ranks_phishing_doc_first(search):
    top = search.vector.search("report a phishing email", top_k=3)
    assert top[0].doc.doc_id == "KB-112"


def test_vector_scores_bounded_by_one(search):
    results = search.vector.search("expense receipt rules", top_k=5)
    assert all(0.0 <= s.score <= 1.0 + 1e-9 for s in results)


def test_vector_identical_query_matches_best():
    docs = [Document("A", "apple banana", "apple banana cherry", "S", 1),
            Document("B", "dog cat", "dog cat bird", "S", 1)]
    index = TfidfVectorIndex(docs)
    assert index.search("apple banana cherry", top_k=1)[0].doc.doc_id == "A"


# --- RRF fusion --------------------------------------------------------------

def test_rrf_fuses_two_rankings_and_prefers_shared_docs():
    a = Document("A", "t", "b", "S", 1)
    b = Document("B", "t", "b", "S", 1)
    c = Document("C", "t", "b", "S", 1)
    fused = reciprocal_rank_fusion(
        [[ScoredDoc(a, 5.0), ScoredDoc(b, 1.0)],
         [ScoredDoc(b, 4.0), ScoredDoc(c, 1.0)]],
        k=60,
    )
    # B appears in both lists, so its fused score beats A and C.
    assert fused[0].doc.doc_id == "B"
    assert math.isclose(fused[0].score, 1 / 62 + 1 / 61, rel_tol=1e-9)


def test_hybrid_search_returns_all_three_rankings(search):
    results = search.search("deploy a service to Kubernetes production", top_k=5)
    assert set(results) == {"keyword", "semantic", "hybrid"}
    assert results["hybrid"][0].doc.doc_id == "KB-103"


# --- re-ranker ---------------------------------------------------------------

def test_rerank_keeps_top_doc_and_is_deterministic(search):
    results = search.search("severity 1 incident response time", top_k=10)
    first = rerank("severity 1 incident response time", results["hybrid"], top_k=5)
    second = rerank("severity 1 incident response time", results["hybrid"], top_k=5)
    assert [s.doc.doc_id for s in first] == [s.doc.doc_id for s in second]
    assert first[0].doc.doc_id == "KB-107"
    assert len(first) == 5


def test_rerank_empty_input_returns_empty():
    assert rerank("anything", [], top_k=5) == []


def test_rerank_retrieval_rank_dominates_title_match():
    # By design the hybrid rank dominates: a title match plus freshness is
    # not enough to overturn a one-rank gap (0.55 rank weight vs 0.15 title
    # + 0.05 freshness). The re-ranker refines order; it does not override
    # retrieval.
    docs = [Document("OLD", "old guide", "vpn setup steps for remote work", "S", 300),
            Document("NEW", "vpn setup", "vpn setup steps for remote work", "S", 2)]
    ranked = [ScoredDoc(d, 1.0) for d in docs]
    out = rerank("vpn setup", ranked, top_k=2)
    assert out[0].doc.doc_id == "OLD"
    assert out[1].doc.doc_id == "NEW"


# --- relevance metrics (hand-computed) ---------------------------------------

def _scored(ids):
    return [ScoredDoc(Document(i, "t", "b", "S", 1), 1.0) for i in ids]


def test_precision_and_recall_at_k():
    judged = {"A": 2, "B": 1, "C": 0}
    ranked = _scored(["A", "X", "B"])
    assert precision_at_k(ranked, judged, 3) == pytest.approx(2 / 3)
    assert recall_at_k(ranked, judged, 3) == pytest.approx(1.0)
    assert recall_at_k(ranked, judged, 1) == pytest.approx(0.5)


def test_ndcg_perfect_ranking_is_one():
    judged = {"A": 2, "B": 1}
    assert ndcg_at_k(_scored(["A", "B"]), judged, 2) == pytest.approx(1.0)
    assert ndcg_at_k(_scored(["B", "A"]), judged, 2) < 1.0


def test_reciprocal_rank_first_hit():
    judged = {"A": 2}
    assert reciprocal_rank(_scored(["X", "A"]), judged) == pytest.approx(0.5)
    assert reciprocal_rank(_scored(["X", "Y"]), judged) == 0.0


def test_evaluate_hybrid_beats_keyword_only_on_seed(search, queries):
    rankings = {"keyword": {}, "hybrid": {}}
    for q in queries:
        res = search.search(q.text, top_k=10)
        rankings["keyword"][q.query_id] = res["keyword"]
        rankings["hybrid"][q.query_id] = res["hybrid"]
    kw = evaluate(rankings["keyword"], queries, k=5)
    hy = evaluate(rankings["hybrid"], queries, k=5)
    assert hy["mrr"] >= kw["mrr"]
    assert hy["ndcg@k"] >= kw["ndcg@k"]


# --- RAG ---------------------------------------------------------------------

def test_rag_answer_is_grounded_with_citations(search):
    ans = answer_question(search, "how do I set up VPN on my laptop")
    assert ans.grounded is True
    assert "KB-101" in ans.citations
    assert "[KB-101]" in ans.answer
    assert "VPN" in ans.answer or "vpn" in ans.answer.lower()


def test_rag_refuses_when_nothing_supports_an_answer(search):
    ans = answer_question(search, "what is the refund policy for lost laptops")
    assert ans.grounded is False
    assert ans.citations == []
    assert "don't have enough information" in ans.answer


def test_rag_answer_only_uses_retrieved_docs(search):
    ans = answer_question(search, "severity 1 incident response time")
    assert ans.grounded is True
    assert set(ans.citations) <= {"KB-107", "KB-108", "KB-103", "KB-104", "KB-112"}


# --- pipeline (Beam-style mirror) --------------------------------------------

def test_pipeline_indexes_all_valid_docs(docs):
    _, stats = run_pipeline(docs)
    assert stats.read == 12
    assert stats.validated == 12
    assert stats.quarantined == 0
    assert stats.indexed == 12
    assert stats.chunks > 12  # some docs split into more than one chunk


def test_pipeline_quarantines_bad_docs():
    bad = Document("KB-999", "", "short", "S", 1)
    good = Document("KB-100", "Good doc", "this body is long enough to pass validation checks", "S", 1)
    _, stats = run_pipeline([bad, good])
    assert stats.quarantined == 1
    assert stats.validated == 1
    assert stats.indexed == 1
    assert "KB-999" in stats.quarantine_reasons[0]


def test_validate_flags_each_bad_field():
    cases = [
        (Document("", "Title", "a body long enough to pass the check", "S", 1), "missing doc_id"),
        (Document("X", "", "a body long enough to pass the check", "S", 1), "missing title"),
        (Document("X", "Title", "short", "S", 1), "body too short"),
        (Document("X", "Title", "a body long enough to pass the check", "S", -1), "negative age_days"),
    ]
    for doc, reason in cases:
        _, error = next(iter(validate_documents([doc])))
        assert error is not None and reason in error


def test_chunking_overlaps_and_covers_full_text():
    doc = Document("D1", "Title", "word " * 120, "S", 1)
    chunks = chunk_document(doc, max_chars=200, overlap_chars=40)
    assert len(chunks) >= 2
    assert chunks[0].text.startswith("Title.")
    assert chunks[-1].text.endswith(doc.text()[-40:])
    assert all(c.doc_id == "D1" for c in chunks)


# --- MCP tools ---------------------------------------------------------------

def test_list_tools_returns_two_typed_tools():
    tools = list_tools()
    assert [t["name"] for t in tools] == ["search_knowledge_base", "answer_question"]
    for tool in tools:
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["required"]


def test_call_tool_search_returns_ranked_docs(search):
    out = call_tool("search_knowledge_base", {"query": "vpn setup", "top_k": 3}, search)
    assert out["results"][0]["doc_id"] == "KB-101"
    assert len(out["results"]) == 3


def test_call_tool_answer_returns_grounded_answer(search):
    out = call_tool("answer_question", {"question": "report a phishing email"}, search)
    assert out["grounded"] is True
    assert "KB-112" in out["citations"]


def test_call_tool_rejects_unknown_tool_and_missing_args(search):
    assert "error" in call_tool("no_such_tool", {}, search)
    assert "error" in call_tool("answer_question", {}, search)
