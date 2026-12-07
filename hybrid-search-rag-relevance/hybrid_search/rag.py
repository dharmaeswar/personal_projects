"""RAG pipeline: hybrid retrieve -> re-rank -> grounded answer.

The answer is composed only from sentences in the retrieved passages, and
every claim carries a [doc_id] citation. Grounding is decided by an
IDF-weighted content-term coverage check on the top-ranked passage: the
passage must cover at least 30% of the query's content-term weight
(content terms = query tokens minus a small stopword list; rare terms weigh
more, so a passage that only shares a common word does not count). When no
passage clears the bar the pipeline refuses to answer and says so plainly
— no answer is invented. There is no LLM call here: answer synthesis is
extractive (top supporting sentences), which is the deterministic stand-in
for the generation step.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .corpus import Document, build_corpus, tokenize
from .rerank import rerank
from .retrieval import HybridSearch

SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
COVERAGE_THRESHOLD = 0.30

STOPWORDS = {
    "how", "do", "does", "did", "i", "me", "my", "we", "you", "your",
    "what", "is", "are", "was", "were", "the", "a", "an", "for", "to",
    "on", "in", "of", "after", "and", "or", "up", "can", "could", "should",
    "would", "it", "its", "this", "that", "with", "by", "from", "at", "as",
    "be", "been", "if", "when", "then", "so", "no", "not", "but", "about",
    "into", "over", "under", "per", "each", "every", "all", "any", "some",
    "get", "got", "make", "take", "use", "using", "used", "please", "tell",
    "show", "give", "find", "need", "want", "like", "know", "set",
}


@dataclass
class RagAnswer:
    question: str
    answer: str
    citations: list[str]
    grounded: bool
    top_doc_ids: list[str]
    coverage: float


def content_terms(question: str) -> list[str]:
    """Query tokens minus stopwords — the terms that must be covered for an
    answer to count as grounded."""
    return [t for t in tokenize(question) if t not in STOPWORDS]


def coverage_score(doc: Document, terms: list[str], docs: list[Document]) -> float:
    """IDF-weighted share of `terms` present in the document's text.
    Terms absent from the whole corpus still count in the denominator, so
    a question about something the corpus never mentions scores near 0."""
    if not terms:
        return 0.0
    n = len(docs)
    df: dict[str, int] = {}
    for d in docs:
        for term in set(tokenize(d.text())):
            df[term] = df.get(term, 0) + 1

    def idf(term: str) -> float:
        return math.log(1 + (n - df.get(term, 0) + 0.5) / (df.get(term, 0) + 0.5))

    doc_terms = set(tokenize(doc.text()))
    total = sum(idf(t) for t in set(terms))
    covered = sum(idf(t) for t in set(terms) if t in doc_terms)
    return covered / total if total > 0 else 0.0


def _supporting_sentence(doc: Document, terms: set[str]) -> str | None:
    """The first sentence of the document sharing the most content terms."""
    best: str | None = None
    best_hits = 0
    for sentence in SENTENCE_RE.split(doc.text()):
        hits = len(set(tokenize(sentence)) & terms)
        if hits > best_hits:
            best_hits = hits
            best = sentence.strip()
    return best if best_hits > 0 else None


def answer_question(
    search: HybridSearch,
    question: str,
    top_k: int = 3,
    docs: list[Document] | None = None,
) -> RagAnswer:
    docs = docs or build_corpus()
    terms = content_terms(question)
    results = search.search(question, top_k=10)
    ranked = rerank(question, results["hybrid"], top_k=top_k)
    top_ids = [s.doc.doc_id for s in ranked]
    coverage = coverage_score(ranked[0].doc, terms, docs) if ranked else 0.0
    if not ranked or coverage < COVERAGE_THRESHOLD:
        return RagAnswer(
            question=question,
            answer="I don't have enough information in the knowledge base to answer this.",
            citations=[],
            grounded=False,
            top_doc_ids=top_ids,
            coverage=round(coverage, 3),
        )
    term_set = set(terms)
    parts: list[str] = []
    citations: list[str] = []
    for scored in ranked:
        sentence = _supporting_sentence(scored.doc, term_set)
        if sentence:
            parts.append(f"{sentence} [{scored.doc.doc_id}]")
            citations.append(scored.doc.doc_id)
    if not parts:
        return RagAnswer(
            question=question,
            answer="I don't have enough information in the knowledge base to answer this.",
            citations=[],
            grounded=False,
            top_doc_ids=top_ids,
            coverage=round(coverage, 3),
        )
    return RagAnswer(
        question=question,
        answer=" ".join(parts),
        citations=citations,
        grounded=True,
        top_doc_ids=top_ids,
        coverage=round(coverage, 3),
    )
