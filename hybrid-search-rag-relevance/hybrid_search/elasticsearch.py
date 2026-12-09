"""Elasticsearch indexing and query shapes for the knowledge base.

This module models — in plain Python dicts, with no cluster — the
Elasticsearch side the Cisco NextGen AI RAG Search role (req 2029566)
calls out: index mappings and analyzers, document indexing shapes,
hybrid query DSL (keyword + kNN vector), and per-term score
explanations in the shape of an ``_explain`` response.

Nothing here talks to a real Elasticsearch cluster and nothing claims
production experience operating one. The point is that the *shapes*
are real: a mapping this module builds could be sent to an index-creation
call unchanged, the query DSL could be sent to a ``_search`` call, and
the scoring explanation reproduces the same BM25 term contributions
``retrieval.BM25Index`` computes, so the numbers agree with the local
search instead of being invented.
"""
from __future__ import annotations

import json
import math

from .corpus import Document, tokenize
from .retrieval import BM25Index

INDEX_NAME = "enterprise-kb"
VECTOR_DIMS = 128

TITLE_BOOST = 3.0
BODY_BOOST = 1.0


def index_mapping() -> dict:
    """Index settings + mappings for the knowledge-base index.

    ``title`` is full text with a ``keyword`` sub-field for exact
    matches and sorting; ``body`` is full text; ``section`` and
    ``doc_id`` are keywords; ``content_vector`` is a ``dense_vector``
    for the semantic side of hybrid search.
    """
    return {
        "settings": {
            "number_of_shards": 1,
            "number_of_replicas": 0,
            "analysis": {
                "analyzer": {
                    "standard": {"type": "standard"},
                    "keyword_lowercase": {
                        "type": "custom",
                        "tokenizer": "keyword",
                        "filter": ["lowercase"],
                    },
                }
            },
        },
        "mappings": {
            "properties": {
                "doc_id": {"type": "keyword"},
                "title": {
                    "type": "text",
                    "analyzer": "standard",
                    "fields": {"keyword": {"type": "keyword"}},
                },
                "body": {"type": "text", "analyzer": "standard"},
                "section": {"type": "keyword"},
                "age_days": {"type": "integer"},
                "content_vector": {
                    "type": "dense_vector",
                    "dims": VECTOR_DIMS,
                    "index": True,
                    "similarity": "cosine",
                },
            }
        },
    }


def validate_mapping(mapping: dict) -> list[str]:
    """Return a list of problems with a mapping (empty means valid)."""
    problems: list[str] = []
    props = mapping.get("mappings", {}).get("properties", {})
    expected = {
        "doc_id": "keyword",
        "title": "text",
        "body": "text",
        "section": "keyword",
        "age_days": "integer",
        "content_vector": "dense_vector",
    }
    for field_name, field_type in expected.items():
        actual = props.get(field_name, {}).get("type")
        if actual is None:
            problems.append(f"missing field: {field_name}")
        elif actual != field_type:
            problems.append(
                f"field {field_name}: type {actual!r}, expected {field_type!r}"
            )
    vector = props.get("content_vector", {})
    if vector.get("dims") != VECTOR_DIMS:
        problems.append(f"content_vector dims must be {VECTOR_DIMS}")
    if vector.get("similarity") != "cosine":
        problems.append("content_vector similarity must be cosine")
    return problems


def analyze(text: str, analyzer: str = "standard") -> list[str]:
    """Tokenize text the way the named analyzer would.

    ``standard`` lowercases and splits on non-alphanumerics (the same
    token stream the local BM25 index uses). ``keyword`` keeps the
    whole input as one token, as a keyword field would.
    """
    if analyzer == "keyword":
        return [text]
    if analyzer == "standard":
        return tokenize(text)
    raise ValueError(f"unknown analyzer: {analyzer!r}")


def index_document(doc: Document, vector: list[float] | None = None) -> dict:
    """Build the index request body for one document.

    Returns the ``_index`` / ``_id`` / ``_source`` shape an index call
    takes. A vector, when given, must match ``VECTOR_DIMS``.
    """
    if vector is not None and len(vector) != VECTOR_DIMS:
        raise ValueError(
            f"content_vector must have {VECTOR_DIMS} dims, got {len(vector)}"
        )
    source: dict = {
        "doc_id": doc.doc_id,
        "title": doc.title,
        "body": doc.body,
        "section": doc.section,
        "age_days": doc.age_days,
    }
    if vector is not None:
        source["content_vector"] = vector
    return {"_index": INDEX_NAME, "_id": doc.doc_id, "_source": source}


def build_query_dsl(
    query_text: str, top_k: int = 10, vector: list[float] | None = None
) -> dict:
    """Build the hybrid query DSL for one question.

    A ``bool/should`` clause pairs a ``multi_match`` (BM25 keyword
    side, title boosted) with a ``knn`` clause (vector side over
    ``content_vector``); a ``rescore`` window carries the top
    candidates to the re-ranker, the same shape the local pipeline
    runs in code. With no vector the ``knn`` clause is omitted.
    """
    if vector is not None and len(vector) != VECTOR_DIMS:
        raise ValueError(
            f"query vector must have {VECTOR_DIMS} dims, got {len(vector)}"
        )
    should: list[dict] = [
        {
            "multi_match": {
                "query": query_text,
                "fields": [f"title^{TITLE_BOOST:g}", "body"],
                "type": "best_fields",
            }
        }
    ]
    if vector is not None:
        should.append(
            {
                "knn": {
                    "field": "content_vector",
                    "query_vector": vector,
                    "k": top_k,
                    "num_candidates": 100,
                }
            }
        )
    dsl: dict = {
        "query": {"bool": {"should": should, "minimum_should_match": 1}},
        "size": top_k,
        "rescore": {
            "window_size": top_k,
            "query": {"rescore_query": {"match_all": {}}},
        },
    }
    return dsl


def explain(index: BM25Index, query_text: str, doc_id: str) -> dict:
    """Per-term BM25 score explanation for one document.

    Mirrors an Elasticsearch ``_explain`` response: the total is the
    sum of the per-term contributions, each showing its idf, term
    frequency, and length-normalisation denominator, computed with the
    same formula ``BM25Index.search`` uses — so the explanation and
    the ranking can never disagree.
    """
    docs = {d.doc_id: d for d in index.docs}
    if doc_id not in docs:
        raise ValueError(f"unknown doc_id: {doc_id!r}")
    doc = docs[doc_id]
    tokens = tokenize(doc.text())
    length = len(tokens)
    q_terms = tokenize(query_text)
    details: list[dict] = []
    total = 0.0
    for term in sorted(set(q_terms)):
        tf = tokens.count(term)
        if tf == 0:
            continue
        idf = index._idf(term)
        denom = tf + index.k1 * (1 - index.b + index.b * length / index._avg_len)
        value = idf * tf * (index.k1 + 1) / denom
        total += value
        details.append(
            {
                "term": term,
                "idf": round(idf, 4),
                "tf": tf,
                "doc_length": length,
                "value": round(value, 4),
            }
        )
    return {
        "doc_id": doc_id,
        "query": query_text,
        "value": round(total, 4),
        "description": "sum of BM25 term contributions (k1=1.5, b=0.75)",
        "details": details,
    }


def to_json(payload: dict) -> str:
    """Render a mapping or query DSL as indented JSON."""
    return json.dumps(payload, indent=2)


# Backwards-friendly alias: the mapping is the index definition.
def index_definition() -> dict:
    return index_mapping()


__all__ = [
    "INDEX_NAME",
    "VECTOR_DIMS",
    "analyze",
    "build_query_dsl",
    "explain",
    "index_definition",
    "index_document",
    "index_mapping",
    "to_json",
    "validate_mapping",
]
