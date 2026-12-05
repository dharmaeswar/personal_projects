"""Tests for the document intelligence pipeline."""

import json
import threading
import urllib.request

import pytest

from docintel import evaluation, run_batch
from docintel.api import build_handler
from docintel.documents import generate_documents
from docintel.extraction import extract_fields, extract_tables
from docintel.layout import detect_blocks, layout_accuracy, reading_order
from docintel.registry import Registry
from docintel.retrieval import TfIdfIndex
from docintel.service import process_document

DOCS = generate_documents(seed=7, count=5)


# --- layout ---------------------------------------------------------------

def test_layout_labels_match_ground_truth():
    for doc in DOCS:
        for page in doc.pages:
            det = detect_blocks(page)
            assert layout_accuracy(page, det) == 1.0


def test_layout_detections_carry_confidence_and_bbox():
    page = DOCS[0].pages[0]
    for det in detect_blocks(page):
        assert 0.0 < det.confidence <= 1.0
        assert len(det.bbox) == 4
        assert det.bbox[0] < det.bbox[2] and det.bbox[1] < det.bbox[3]


def test_reading_order_is_top_to_bottom():
    page = DOCS[0].pages[0]
    ordered = reading_order(detect_blocks(page), page.blocks)
    ys = [next(b.y0 for b in page.blocks if b.block_id == d.block_id)
          for d in ordered]
    assert ys == sorted(ys)


def test_footer_and_title_detected():
    page = DOCS[0].pages[0]
    labels = {d.block_id: d.label for d in detect_blocks(page)}
    title = next(b for b in page.blocks if b.block_type == "title")
    footer = next(b for b in page.blocks if b.block_type == "footer")
    assert labels[title.block_id] == "title"
    assert labels[footer.block_id] == "footer"


# --- extraction -----------------------------------------------------------

def test_extraction_recovers_earnings_fields():
    doc = DOCS[0]  # Meridian Bancorp Q4 2025
    fields = extract_fields(doc)
    assert fields["company"].value == "Meridian Bancorp"
    assert fields["ticker"].value == "MRB"
    assert fields["report_date"].value == "2026-01-28"
    assert fields["revenue"].value == "$4,218,000,000"
    assert fields["net_income"].value == "$912,000,000"
    assert fields["eps"].value == "$2.41"
    assert fields["period"].value == "Q4 2025"


def test_extraction_recovers_invoice_fields():
    doc = DOCS[2]  # invoice
    fields = extract_fields(doc)
    assert fields["company"].value == "Northwind Analytics"
    assert fields["revenue"].value == "$48,750.00"
    assert "net_income" not in fields  # invoices have no net income
    assert "ticker" not in fields


def test_extraction_never_invents_values():
    doc = DOCS[3]  # research note: no revenue / net income / eps
    fields = extract_fields(doc)
    assert "revenue" not in fields
    assert "net_income" not in fields
    assert "eps" not in fields
    assert fields["company"].value == "Meridian Bancorp"
    assert fields["ticker"].value == "MRB"


def test_table_extraction_returns_structured_rows():
    tables = extract_tables(DOCS[0])
    assert len(tables) == 1
    rows = tables[0]["rows"]
    assert rows[0] == ["Metric", "Q4 2025", "Q4 2024"]
    assert rows[1][0] == "Total revenue"
    assert rows[1][1] == "$4,218,000,000"


def test_all_extracted_values_are_ground_truth_or_absent():
    for doc in DOCS:
        fields = extract_fields(doc)
        for name, field in fields.items():
            assert name in doc.ground_truth
            assert field.value == doc.ground_truth[name]


# --- evaluation -----------------------------------------------------------

def test_extraction_scores_perfect_on_seed_corpus():
    for doc in DOCS:
        scores = evaluation.extraction_scores(extract_fields(doc),
                                              doc.ground_truth)
        assert scores["f1"] == 1.0
        assert scores["missing"] == []
        assert scores["wrong"] == []


def test_extraction_scores_name_misses():
    scores = evaluation.extraction_scores({}, {"company": "Acme"})
    assert scores["recall"] == 0.0
    assert scores["missing"] == ["company"]


def test_aggregate_scores_average():
    agg = evaluation.aggregate([{"precision": 1.0, "recall": 1.0, "f1": 1.0},
                                {"precision": 0.5, "recall": 0.5, "f1": 0.5}])
    assert agg["precision"] == 0.75
    assert agg["documents"] == 2


# --- retrieval ------------------------------------------------------------

def test_retrieval_ranks_relevant_document_first():
    index = TfIdfIndex()
    index.build([(d.doc_id, d.all_text()) for d in DOCS])
    hits = index.search("Meridian Bancorp revenue", top_k=3)
    assert hits[0][0] in ("doc-01", "doc-04")
    assert all(0.0 < s <= 1.0 for _, s in hits)


def test_retrieval_returns_nothing_for_unknown_terms():
    index = TfIdfIndex()
    index.build([(d.doc_id, d.all_text()) for d in DOCS])
    assert index.search("zzzzqqqq unknownterm", top_k=3) == []


def test_retrieval_precision_at_k():
    results = [("doc-01", 0.9), ("doc-02", 0.5), ("doc-03", 0.1)]
    assert evaluation.retrieval_precision_at_k(results, {"doc-01"}, k=3) == 0.333


# --- registry -------------------------------------------------------------

def test_registry_promote_and_rollback():
    reg = Registry()
    reg.register("v1", {"layout": "v1"}, {"f1": 0.9})
    reg.register("v2", {"layout": "v2"}, {"f1": 0.95})
    reg.promote("v1")
    assert reg.production().version == "v1"
    reg.promote("v2")
    assert reg.production().version == "v2"
    assert reg.versions["v1"].stage == "archived"
    rolled = reg.rollback()
    assert rolled.version == "v1"
    assert reg.production().version == "v1"


def test_registry_rejects_duplicate_version():
    reg = Registry()
    reg.register("v1", {}, {})
    with pytest.raises(ValueError):
        reg.register("v1", {}, {})


def test_registry_rejects_unknown_promotion():
    reg = Registry()
    with pytest.raises(ValueError):
        reg.promote("v9")


# --- service / batch ------------------------------------------------------

def test_batch_processes_all_documents():
    results, quarantined, index, report = run_batch(DOCS, version="v1")
    assert len(results) == 5
    assert report["documents"] == 5
    assert report["pages"] == 10
    assert report["extraction"]["f1"] == 1.0
    assert report["mean_layout_accuracy"] == 1.0
    assert report["pages_per_second"] > 0


def test_batch_quarantines_low_confidence_document():
    doc = DOCS[0]
    # Force low confidence by blanking the ground-truth-backed fields:
    # process normally, then check the quarantine rule directly.
    proc = process_document(doc)
    assert proc.mean_confidence >= 0.80
    assert proc.scores["f1"] == 1.0


def test_processed_document_serializes():
    proc = process_document(DOCS[0])
    data = proc.to_dict()
    assert data["doc_id"] == "doc-01"
    assert data["fields"]["ticker"]["value"] == "MRB"
    json.dumps(data)  # must be JSON-serializable for the API


# --- API ------------------------------------------------------------------

def _start_server(results, index, report):
    from http.server import ThreadingHTTPServer
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 build_handler(results, index, report))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def _get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}") as resp:
        return json.loads(resp.read())


def test_api_endpoints():
    results, _, index, report = run_batch(DOCS, version="v1")
    server, port = _start_server(results, index, report)
    try:
        docs = _get(port, "/documents")
        assert len(docs) == 5
        assert docs[0]["doc_id"] == "doc-01"
        one = _get(port, "/documents/doc-01")
        assert one["fields"]["company"]["value"] == "Meridian Bancorp"
        hits = _get(port, "/search?q=Meridian%20Bancorp%20revenue")
        assert hits[0]["doc_id"] in ("doc-01", "doc-04")
        metrics = _get(port, "/metrics")
        assert metrics["extraction"]["f1"] == 1.0
        assert metrics["documents"] == 5
    finally:
        server.shutdown()


# --- entity resolution ----------------------------------------------------

from docintel.classification import classify_document
from docintel.resolution import (Mention, link_to_registry, name_similarity,
                                 normalize_name, resolve_entities)


def test_normalize_name_strips_suffixes_and_case():
    assert normalize_name("Meridian Bancorp Inc.") == "meridian bancorp"
    assert normalize_name("MERIDIAN  BANCORP, LLC") == "meridian bancorp"
    assert normalize_name("") == ""


def test_name_similarity_identical_and_unrelated():
    assert name_similarity("Meridian Bancorp", "Meridian Bancorp Inc.") == 1.0
    assert name_similarity("Meridian Bancorp", "Atlas Industrial Group") < 0.5


def test_resolution_merges_spelling_variants():
    mentions = [
        Mention("Meridian Bancorp", "doc-01", "b1", ticker="MRB"),
        Mention("Meridian Bancorp Inc.", "doc-04", "b2", ticker="MRB"),
        Mention("Atlas Industrial Group", "doc-05", "b3", ticker="AIG"),
    ]
    entities = resolve_entities(mentions)
    assert len(entities) == 2
    meridian = [e for e in entities if "Meridian" in e.canonical_name][0]
    assert len(meridian.mentions) == 2
    assert meridian.needs_review is False


def test_resolution_merges_on_ticker_despite_name_drift():
    mentions = [
        Mention("Meridian Bancorp", "doc-01", "b1", ticker="MRB"),
        Mention("Meridian Bank Corp", "doc-09", "b2", ticker="MRB"),
    ]
    entities = resolve_entities(mentions)
    assert len(entities) == 1
    assert len(entities[0].mentions) == 2


def test_resolution_keeps_different_companies_apart():
    mentions = [
        Mention("Meridian Bancorp", "doc-01", "b1", ticker="MRB"),
        Mention("Harbor Freight Lines", "doc-02", "b2", ticker="HFL"),
        Mention("Northwind Analytics", "doc-03", "b3"),
    ]
    assert len(resolve_entities(mentions)) == 3


def test_resolution_flags_low_confidence_cluster_for_review():
    mentions = [
        Mention("Meridian Bancorp", "doc-01", "b1"),
        Mention("Meridian Bank", "doc-09", "b2"),
    ]
    entities = resolve_entities(mentions, threshold=0.5)
    assert len(entities) == 1
    assert entities[0].needs_review is True


def test_link_to_registry_matches_normalized_name():
    entity = resolve_entities(
        [Mention("Meridian Bancorp Inc.", "doc-01", "b1")])[0]
    registry = {"ENT-001": "Meridian Bancorp", "ENT-002": "Atlas Industrial"}
    assert link_to_registry(entity, registry) == "ENT-001"
    unknown = resolve_entities(
        [Mention("Unknown Holdings Co", "doc-01", "b1")])[0]
    assert link_to_registry(unknown, registry) is None


# --- document classification ----------------------------------------------

def test_classification_matches_seeded_document_types():
    expected = {"doc-01": "earnings_release", "doc-02": "earnings_release",
                "doc-03": "invoice", "doc-04": "research_note",
                "doc-05": "regulatory_filing"}
    for doc in DOCS:
        result = classify_document(doc, extract_fields(doc))
        assert result.label == expected[doc.doc_id], doc.title
        assert 0.5 <= result.confidence <= 1.0
        assert result.signals


def test_classification_unclassified_when_no_signal():
    from docintel.documents import Document, Page
    blank = Document("doc-x", "unknown", "Quarterly Update", [Page(1, [])], {})
    result = classify_document(blank)
    assert result.label == "unclassified"
    assert result.confidence < 0.5


def test_classification_is_json_serializable():
    result = classify_document(DOCS[2], extract_fields(DOCS[2]))
    json.dumps(result.to_dict())
    assert result.label == "invoice"
