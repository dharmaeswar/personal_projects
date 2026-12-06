"""Tests for grounded retrieval over seeded credit research notes."""

from fi_trading.research_retrieval import (
    RetrievalIndex,
    build_brief,
    seed_research_notes,
)


def _index():
    return RetrievalIndex(seed_research_notes())


def test_seed_notes_count():
    assert len(seed_research_notes()) == 6


def test_search_ranks_energy_note_first():
    index = _index()
    results = index.search("high yield energy spreads stress", top_k=3)
    assert results
    assert results[0][0].note_id == "CR-02"
    assert results[0][1] > 0.0


def test_search_ranks_rfq_note_first():
    index = _index()
    results = index.search("request for quote dealer expiry hit rate", top_k=3)
    assert results[0][0].note_id == "CR-03"


def test_search_returns_empty_for_unrelated_query():
    index = _index()
    assert index.search("quantum computing qubits", top_k=3) == []


def test_search_returns_empty_for_empty_query():
    index = _index()
    assert index.search("", top_k=3) == []
    assert index.search("   ", top_k=3) == []


def test_search_scores_descending():
    index = _index()
    results = index.search("spreads widened execution slippage", top_k=3)
    scores = [score for _, score in results]
    assert scores == sorted(scores, reverse=True)
    assert len(results) == 3


def test_brief_cites_retrieved_notes_only():
    index = _index()
    brief, results = build_brief(index, "high yield energy spreads stress")
    assert brief.insufficient_evidence is False
    retrieved_ids = {note.note_id for note, _ in results}
    assert brief.validate(retrieved_ids) is True
    assert brief.claims[0]["citation"] == "CR-02"


def test_brief_insufficient_evidence_for_unrelated_question():
    index = _index()
    brief, _ = build_brief(index, "quantum computing qubits")
    assert brief.insufficient_evidence is True
    assert brief.claims == []
    assert brief.validate(set()) is True


def test_brief_validation_rejects_uncited_claim():
    index = _index()
    brief, results = build_brief(index, "retail high yield spreads widened")
    retrieved_ids = {note.note_id for note, _ in results}
    assert brief.validate(retrieved_ids) is True
    assert brief.validate({"CR-99"}) is False


def test_brief_deterministic():
    index = _index()
    first, _ = build_brief(index, "technology investment grade spreads stable")
    second, _ = build_brief(index, "technology investment grade spreads stable")
    assert [c["citation"] for c in first.claims] == [c["citation"] for c in second.claims]
    assert first.claims[0]["citation"] == "CR-06"
