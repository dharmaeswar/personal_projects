"""Beam-style ingestion pipeline (local mirror of Dataflow / Apache Beam).

Each stage is a small generator function named after the Beam concept it
mirrors — Read, ParDo validation, fixed-window chunking, and index build —
so the pipeline logic maps one-to-one onto a Dataflow job while running on
the standard library only. No Beam, Dataflow, or GCP service is called, and
nothing here claims production Dataflow experience. Invalid documents are
quarantined with a reason instead of failing the run.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .corpus import Document, tokenize
from .retrieval import BM25Index, TfidfVectorIndex

SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass
class PipelineStats:
    read: int = 0
    validated: int = 0
    quarantined: int = 0
    chunks: int = 0
    indexed: int = 0
    quarantine_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    text: str


def read_documents(docs: list[Document]):
    """Read stage: yields documents as they arrive from the source."""
    yield from docs


def validate_documents(docs):
    """ParDo validation stage: yields (doc, error) — error is None when the
    document passes schema, required-field, and content checks."""
    for doc in docs:
        if not doc.doc_id.strip():
            yield doc, "missing doc_id"
        elif not doc.title.strip():
            yield doc, "missing title"
        elif len(doc.body.strip()) < 20:
            yield doc, "body too short (<20 chars)"
        elif doc.age_days < 0:
            yield doc, "negative age_days"
        else:
            yield doc, None


def chunk_document(doc: Document, max_chars: int = 200, overlap_chars: int = 40) -> list[Chunk]:
    """Fixed-window chunking with overlap (the same shape as the chunking
    step a RAG ingestion pipeline runs before embedding)."""
    text = doc.text()
    chunks: list[Chunk] = []
    start = 0
    index = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        chunks.append(Chunk(f"{doc.doc_id}#c{index}", doc.doc_id, text[start:end]))
        if end >= len(text):
            break
        start = end - overlap_chars
        index += 1
    return chunks


def run_pipeline(docs: list[Document]) -> tuple[dict[str, object], PipelineStats]:
    """Run read -> validate -> chunk -> index and return the built indexes
    plus run statistics. Quarantined documents never reach the index."""
    stats = PipelineStats()
    valid: list[Document] = []
    for doc in read_documents(docs):
        stats.read += 1
        _, error = next(iter(validate_documents([doc])))
        if error:
            stats.quarantined += 1
            stats.quarantine_reasons.append(f"{doc.doc_id}: {error}")
            continue
        stats.validated += 1
        valid.append(doc)
    chunks: list[Chunk] = []
    for doc in valid:
        chunks.extend(chunk_document(doc))
    stats.chunks = len(chunks)
    stats.indexed = len(valid)
    indexes = {
        "bm25": BM25Index(valid),
        "vector": TfidfVectorIndex(valid),
        "chunks": chunks,
    }
    return indexes, stats


def tokenize_query(query: str) -> list[str]:
    return tokenize(query)
