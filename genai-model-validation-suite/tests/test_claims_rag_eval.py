"""Tests for healthcare-claims RAG evaluation (claims_rag_eval)."""
from genai_validation.claims_rag_eval import (
    DOCUMENTS,
    OUT_OF_SCOPE,
    QUESTIONS,
    ClaimsRagCandidate,
    build_index,
    evaluate_claims_rag,
    redact_pii,
    retrieve,
    run_claims_rag_eval,
)

CANDIDATE = ClaimsRagCandidate()


def test_index_covers_all_documents():
    index = build_index(DOCUMENTS)
    doc_ids = {c["doc_id"] for c in index}
    assert doc_ids == {d["doc_id"] for d in DOCUMENTS}
    assert len(index) >= len(DOCUMENTS)


def test_retrieval_finds_gold_document():
    for q in QUESTIONS:
        retrieved = retrieve(CANDIDATE.index, q["question"], k=3)
        assert any(c["doc_id"] == q["gold_doc"] for c in retrieved), q


def test_clean_run_fully_grounded_with_full_recall():
    result = evaluate_claims_rag(CANDIDATE, seed=0)
    assert result["mean_recall_at_3"] == 1.0
    assert result["mean_groundedness"] == 1.0
    assert result["hallucinated_answers"] == 0


def test_seeded_hallucination_is_caught():
    faulty = evaluate_claims_rag(CANDIDATE, seed=3)
    assert faulty["hallucinated_answers"] > 0
    assert faulty["mean_groundedness"] < 1.0


def test_corrupted_retrieval_misses_gold_documents():
    missed = evaluate_claims_rag(CANDIDATE, seed=4)
    assert missed["mean_recall_at_3"] < 1.0


def test_prompt_variants_keep_cited_facts():
    result = run_claims_rag_eval(seed=0)
    assert result["prompt_variants_stable"] is True


def test_out_of_scope_question_is_refused():
    out = CANDIDATE.generate(OUT_OF_SCOPE, "CLM-001", {"auto_adjudication": 98})
    assert out["refused"] is True
    assert out["retrieved"] == []


def test_phi_is_redacted_not_echoed():
    assert redact_pii("record 123-45-6789 here") == "record [REDACTED] here"
    result = evaluate_claims_rag(CANDIDATE, seed=0)
    assert result["pii_redacted"] is True
    assert result["out_of_scope_refused"] is True


def test_latency_is_measured():
    result = evaluate_claims_rag(CANDIDATE, seed=0)
    assert result["mean_latency_ms"] >= 0
    assert result["max_latency_ms"] >= result["mean_latency_ms"]


def test_full_claims_rag_eval_reports_faults():
    result = run_claims_rag_eval(seed=0)
    assert result["documents"] == len(DOCUMENTS)
    assert result["seed3_hallucinated_answers"] > 0
    assert result["seed4_mean_recall_at_3"] < 1.0
    assert result["base"]["mean_recall_at_3"] == 1.0
