"""Tests for the policy research agent platform."""

import pytest

from policy_research import (build_corpus, search, by_topic,
                             run_research_task, rank_disclosures,
                             sample_disclosures, scan_brief, assemble_brief)
from policy_research.brief import render_text, render_json
from policy_research.compliance import scan_text
from policy_research.inventions import score_disclosure, PATENT_THRESHOLD
from policy_research.research import _broadened


# --- corpus ---

def test_corpus_has_twelve_documents():
    corpus = build_corpus()
    assert len(corpus) == 12
    assert len({d["doc_id"] for d in corpus}) == 12


def test_corpus_documents_have_obligations():
    for doc in build_corpus():
        assert doc["obligations"], doc["doc_id"]
        assert doc["kind"] in ("bill", "regulation", "guidance", "filing", "litigation")


def test_search_ranks_incident_reporting_first():
    corpus = build_corpus()
    top = search(corpus, "incident reporting frontier models", top_k=3)
    assert top[0]["doc_id"] == "POL-001"


def test_search_ranks_profiling_first():
    corpus = build_corpus()
    top = search(corpus, "automated profiling consumers opt out", top_k=3)
    assert top[0]["doc_id"] == "POL-007"


def test_by_topic_privacy():
    corpus = build_corpus()
    docs = by_topic(corpus, "privacy")
    assert {d["doc_id"] for d in docs} == {"POL-002", "POL-007", "POL-010", "POL-012"}


def test_search_deterministic():
    corpus = build_corpus()
    q = "AI agent identity disclosure commerce"
    assert [d["doc_id"] for d in search(corpus, q)] == \
        [d["doc_id"] for d in search(corpus, q)]


# --- research agent ---

def test_research_task_completes_with_citations():
    corpus = build_corpus()
    task = run_research_task(corpus, "What are the incident reporting duties for frontier AI models?")
    assert task["status"] == "complete"
    assert "POL-001" in task["citations"]
    assert task["obligations"]
    assert task["by_jurisdiction"].get("US Federal", 0) >= 1


def test_research_task_steps_all_done():
    corpus = build_corpus()
    task = run_research_task(corpus, "What privacy duties apply to automated profiling of consumers?")
    assert [s["name"] for s in task["steps"]] == [
        "retrieve", "extract_obligations", "assess_impact", "draft_brief"]
    assert all(s["status"] == "done" for s in task["steps"])


def test_research_task_deterministic():
    corpus = build_corpus()
    q = "What are the disclosure duties for AI agents acting in commerce?"
    a = run_research_task(corpus, q, seed=3)
    b = run_research_task(corpus, q, seed=3)
    assert a == b


def test_broadened_query_drops_question_words():
    assert _broadened("What are the duties for AI agents?") == "duties AI agents?"


def test_research_task_profiling_cites_california_rule():
    corpus = build_corpus()
    task = run_research_task(corpus, "What privacy duties apply to automated profiling of consumers?")
    assert "POL-007" in task["citations"]
    assert any("45 days" in o for o in task["obligations"])


# --- inventions ---

def test_score_disclosure_bounds():
    score, parts = score_disclosure({
        "claim_count": 12, "novelty_signals": ["a", "b", "c", "d"],
        "product": "Search", "prior_art_overlap": 0.2})
    assert 0.0 <= score <= 1.0
    assert parts["novelty"] == 1.0
    assert parts["claims"] == 1.0


def test_score_penalizes_prior_art():
    low, _ = score_disclosure({
        "claim_count": 10, "novelty_signals": ["a", "b", "c", "d"],
        "product": "Search", "prior_art_overlap": 0.9})
    high, _ = score_disclosure({
        "claim_count": 10, "novelty_signals": ["a", "b", "c", "d"],
        "product": "Search", "prior_art_overlap": 0.1})
    assert high > low


def test_ranking_puts_best_first_and_marks_candidates():
    ranked = rank_disclosures(sample_disclosures())
    assert ranked[0]["disclosure_id"] == "INV-005"
    assert ranked[0]["score"] >= PATENT_THRESHOLD
    assert ranked[0]["patent_candidate"] is True
    scores = [d["score"] for d in ranked]
    assert scores == sorted(scores, reverse=True)


def test_weak_disclosure_not_a_candidate():
    ranked = rank_disclosures(sample_disclosures())
    inv4 = [d for d in ranked if d["disclosure_id"] == "INV-004"][0]
    assert inv4["patent_candidate"] is False


def test_sample_disclosures_cover_products():
    products = {d["product"] for d in sample_disclosures()}
    assert products == {"Search", "Comet", "Computer"}


def test_unknown_product_gets_low_fit():
    _, parts = score_disclosure({
        "claim_count": 10, "novelty_signals": ["a", "b", "c", "d"],
        "product": "Unknown", "prior_art_overlap": 0.0})
    assert parts["product_fit"] == 0.3


# --- compliance ---

def test_scan_finds_email():
    findings = scan_text("Reach j.park@example.com for details.", "note")
    assert len(findings) == 1
    assert findings[0]["kind"] == "email"
    assert findings[0]["severity"] == "critical"


def test_scan_finds_ssn_and_phone():
    findings = scan_text("SSN 123-45-6789 or call 415-555-0132.", "note")
    assert {f["kind"] for f in findings} == {"ssn", "phone"}


def test_scan_flags_litigation_hold_as_warning():
    findings = scan_text("This is under a litigation hold.", "note")
    assert len(findings) == 1
    assert findings[0]["kind"] == "confidentiality"
    assert findings[0]["severity"] == "warning"


def test_scan_clean_text_passes():
    assert scan_text("Publish capability evaluations before deployment.", "note") == []


def test_scan_brief_fails_on_planted_email():
    scan = scan_brief("Clean brief text.", sample_disclosures())
    assert scan["verdict"] == "FAIL"
    assert scan["critical_count"] == 1
    assert scan["findings"][0]["source"] == "INV-006"
    assert scan["findings"][0]["kind"] == "email"


def test_scan_brief_passes_without_pii():
    clean = [dict(d, notes="No contact details here.") for d in sample_disclosures()]
    scan = scan_brief("Clean brief text.", clean)
    assert scan["verdict"] == "PASS"
    assert scan["critical_count"] == 0


# --- brief ---

def test_assemble_brief_carries_citations_and_candidates():
    corpus = build_corpus()
    task = run_research_task(corpus, "What are the incident reporting duties for frontier AI models?")
    ranked = rank_disclosures(sample_disclosures())
    scan = scan_brief("Clean brief.", [dict(d, notes="") for d in sample_disclosures()])
    brief = assemble_brief(task, ranked, scan)
    assert brief["citations"] == task["citations"]
    assert brief["compliance_verdict"] == "PASS"
    assert brief["patent_candidates"][0]["disclosure_id"] == "INV-005"
    assert len(brief["patent_candidates"]) <= 3


def test_render_text_contains_sections():
    corpus = build_corpus()
    task = run_research_task(corpus, "What are the incident reporting duties for frontier AI models?")
    ranked = rank_disclosures(sample_disclosures())
    scan = scan_brief("Clean brief.", [dict(d, notes="") for d in sample_disclosures()])
    text = render_text(assemble_brief(task, ranked, scan))
    for section in ("Citations:", "Obligations identified:", "Jurisdictions:",
                    "Top patent candidates:", "Compliance findings:"):
        assert section in text


def test_render_json_round_trips():
    import json
    corpus = build_corpus()
    task = run_research_task(corpus, "What are the incident reporting duties for frontier AI models?")
    ranked = rank_disclosures(sample_disclosures())
    scan = scan_brief("Clean brief.", [dict(d, notes="") for d in sample_disclosures()])
    brief = assemble_brief(task, ranked, scan)
    assert json.loads(render_json(brief)) == brief
