"""Hybrid GraphRAG: grounded answers, citations, refusal, reranking."""

from graphrag_product.graphrag import GraphRAG


def test_cap_rate_answer_is_grounded_and_cited():
    rag = GraphRAG()
    answer = rag.ask("What is the cap rate on the Horizon Fixed Indexed Annuity?")
    assert not answer["refused"]
    assert "5.25" in answer["answer"]
    assert "annuity-fixed-indexed" in ",".join(answer["citations"])
    assert "Horizon Fixed Indexed Annuity" in answer["entities"]


def test_multi_hop_rider_question():
    rag = GraphRAG()
    answer = rag.ask("Which rider is available only on the Horizon Fixed Indexed Annuity "
                     "and what is its annual fee?")
    assert not answer["refused"]
    assert "Guaranteed Lifetime Withdrawal Benefit" in answer["answer"]
    assert "0.95" in answer["answer"]


def test_unknown_question_is_refused_not_invented():
    rag = GraphRAG()
    answer = rag.ask("What is the surrender charge on the Mars Colony annuity?")
    assert answer["refused"]
    assert answer["answer"] is None


def test_retirement_match_answer():
    rag = GraphRAG()
    answer = rag.ask("What is the employer match formula for the retirement plan?")
    assert not answer["refused"]
    assert "retirement-401k-plan" in ",".join(answer["citations"])


def test_vector_search_needs_two_term_overlap():
    rag = GraphRAG()
    # A single generic word must not produce a hit.
    assert rag.vector_store.search("the", k=3) == []
    hits = rag.vector_store.search("surrender charge schedule annuity", k=3)
    assert hits
    # The fixed-indexed schedule chunk must be in the top 3; the shorter
    # variable-annuity chunk may outrank it on cosine (fewer diluting terms).
    assert "annuity-fixed-indexed" in {h["doc_id"] for h in hits}
    assert all("surrender" in h["text"].lower() for h in hits)
    assert hits == sorted(hits, key=lambda h: -h["score"])
