"""Tests for the Elasticsearch indexing / query shapes."""
from __future__ import annotations

import json

import pytest

from hybrid_search.corpus import build_corpus
from hybrid_search.elasticsearch import (
    INDEX_NAME,
    VECTOR_DIMS,
    analyze,
    build_query_dsl,
    explain,
    index_document,
    index_mapping,
    to_json,
    validate_mapping,
)
from hybrid_search.retrieval import BM25Index


def test_mapping_has_required_fields_with_right_types():
    mapping = index_mapping()
    assert validate_mapping(mapping) == []
    props = mapping["mappings"]["properties"]
    assert props["title"]["type"] == "text"
    assert props["title"]["fields"]["keyword"]["type"] == "keyword"
    assert props["content_vector"]["type"] == "dense_vector"
    assert props["content_vector"]["dims"] == VECTOR_DIMS
    assert props["content_vector"]["similarity"] == "cosine"


def test_validate_mapping_catches_missing_and_wrong_fields():
    mapping = index_mapping()
    del mapping["mappings"]["properties"]["body"]
    mapping["mappings"]["properties"]["section"]["type"] = "text"
    problems = validate_mapping(mapping)
    assert any("missing field: body" in p for p in problems)
    assert any("section" in p for p in problems)


def test_analyze_standard_lowercases_and_tokenizes():
    assert analyze("VPN Setup, Laptop!") == ["vpn", "setup", "laptop"]


def test_analyze_keyword_keeps_whole_input_as_one_token():
    assert analyze("VPN setup", analyzer="keyword") == ["VPN setup"]


def test_analyze_unknown_analyzer_raises():
    with pytest.raises(ValueError):
        analyze("vpn", analyzer="ngram")


def test_index_document_shape_and_vector_validation():
    doc = build_corpus()[0]
    body = index_document(doc)
    assert body["_index"] == INDEX_NAME
    assert body["_id"] == "KB-101"
    assert body["_source"]["title"] == doc.title
    assert "content_vector" not in body["_source"]
    with pytest.raises(ValueError):
        index_document(doc, vector=[0.1] * 10)
    with_vector = index_document(doc, vector=[0.0] * VECTOR_DIMS)
    assert len(with_vector["_source"]["content_vector"]) == VECTOR_DIMS


def test_query_dsl_keyword_only_has_multi_match_and_size():
    dsl = build_query_dsl("how do I set up VPN", top_k=5)
    assert dsl["size"] == 5
    should = dsl["query"]["bool"]["should"]
    assert len(should) == 1
    multi = should[0]["multi_match"]
    assert multi["query"] == "how do I set up VPN"
    assert "title^3" in multi["fields"]
    assert "body" in multi["fields"]
    assert "rescore" in dsl
    json.loads(to_json(dsl))  # DSL must be JSON-serializable


def test_query_dsl_with_vector_adds_knn_clause():
    dsl = build_query_dsl("vpn setup", vector=[0.0] * VECTOR_DIMS)
    should = dsl["query"]["bool"]["should"]
    assert len(should) == 2
    knn = should[1]["knn"]
    assert knn["field"] == "content_vector"
    assert knn["k"] == 10
    assert len(knn["query_vector"]) == VECTOR_DIMS
    with pytest.raises(ValueError):
        build_query_dsl("vpn", vector=[0.0] * 3)


def test_explain_sums_to_total_and_matches_bm25_ranking():
    docs = build_corpus()
    index = BM25Index(docs)
    query = "how do I set up VPN on my laptop"
    ranked = index.search(query, top_k=10)
    top = ranked[0]
    assert top.score > 0
    explanation = explain(index, query, top.doc.doc_id)
    detail_sum = sum(d["value"] for d in explanation["details"])
    assert abs(detail_sum - explanation["value"]) < 0.01
    assert abs(explanation["value"] - round(top.score, 4)) < 0.01
    assert explanation["details"]
    assert all(d["tf"] >= 1 for d in explanation["details"])


def test_explain_unknown_doc_raises():
    index = BM25Index(build_corpus())
    with pytest.raises(ValueError):
        explain(index, "vpn", "KB-999")
