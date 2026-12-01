"""Ranked file search for a Space-style workspace.

The base query engine answers AND full-text matches with no ranking:
every match is equal, so a broad term returns an unranked pile. Search
in Space has to rank: a file whose title matches the query and whose
body repeats the terms is a better answer than a file that mentions a
term once in passing, and a stale file is usually a worse answer than a
fresh one.

This module adds that ranking on top of the existing inverted index,
without changing the index or the store:

- ``Ranker`` scores candidate documents with BM25 (Robertson et al.):
  term frequency saturated by document length, inverse document
  frequency from the index's posting lists, and a title boost (title
  tokens count 3x) because a title match is a stronger signal than a
  body match.
- Candidates come from the UNION of the query terms' posting lists
  (OR semantics), so a document matching two of three terms still
  ranks; the old AND path in ``query.py`` is untouched.
- An optional freshness weight nudges recently updated files up. It
  defaults to 0 (pure BM25) and is only applied when a document
  carries a numeric ``updated_days_ago`` field, so it never invents a
  date for a document that has none.
- ``candidate_limit`` prunes the candidate set to the N documents
  matching the most query terms before scoring. That is the
  latency-vs-accuracy knob the quality harness in
  ``search_quality.py`` measures: pruning saves scoring work on large
  collections and costs accuracy when the pruned-away documents were
  the relevant ones.

All data here is synthetic and local. Nothing connects to a real
search backend, and the scores are local-model numbers, not
production measurements.
"""

from __future__ import annotations

import math
from collections import Counter

from .index import tokenize

K1 = 1.5
B = 0.75
TITLE_BOOST = 3
DEFAULT_TITLE_FIELDS = ("title", "name", "filename")


class Ranker:
    """BM25 ranking over one (tenant, collection) in the store + index."""

    def __init__(self, store, index, title_fields=DEFAULT_TITLE_FIELDS):
        self.store = store
        self.index = index
        self.title_fields = set(title_fields)

    def _doc_terms(self, doc) -> Counter:
        """Weighted term counts: title-field tokens count TITLE_BOOST times."""
        counts: Counter = Counter()
        for name, value in doc.fields.items():
            if not isinstance(value, str):
                continue
            weight = TITLE_BOOST if name in self.title_fields else 1
            for term in tokenize(value):
                counts[term] += weight
        return counts

    def _doc_length(self, counts: Counter) -> int:
        return sum(counts.values())

    def search(self, tenant: str, collection: str, query_text: str,
               limit: int = 10, candidate_limit: int | None = None,
               freshness_weight: float = 0.0) -> list[tuple[str, float]]:
        """Return [(doc_id, score)] ranked best first, at most ``limit``.

        ``candidate_limit`` caps the scored candidate set to the N docs
        matching the most query terms (ties broken by doc id, so the
        prune is deterministic). ``None`` scores every candidate.
        """
        terms = tokenize(query_text)
        if not terms:
            return []
        docs = self.store.all(tenant, collection)
        if not docs:
            return []
        by_id = {d.doc_id: d for d in docs}
        n_docs = len(docs)

        # Candidate set: union of posting lists, with a per-doc count of
        # how many distinct query terms matched (for pruning).
        term_hits: Counter = Counter()
        for term in set(terms):
            for doc_id in self.index.docs_for_term(tenant, collection, term):
                if doc_id in by_id:
                    term_hits[doc_id] += 1
        if not term_hits:
            return []
        candidates = sorted(term_hits, key=lambda d: (-term_hits[d], d))
        if candidate_limit is not None:
            candidates = candidates[:candidate_limit]

        # Document lengths and average length, over the candidate set.
        counts = {doc_id: self._doc_terms(by_id[doc_id]) for doc_id in candidates}
        lengths = {doc_id: self._doc_length(c) for doc_id, c in counts.items()}
        avgdl = sum(lengths.values()) / len(lengths) if lengths else 0.0

        scored: list[tuple[str, float]] = []
        for doc_id in candidates:
            score = 0.0
            for term in set(terms):
                df = len(self.index.docs_for_term(tenant, collection, term))
                if df == 0:
                    continue
                idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
                tf = counts[doc_id].get(term, 0)
                if tf == 0:
                    continue
                denom = tf + K1 * (1 - B + B * lengths[doc_id] / avgdl) if avgdl else tf + K1
                score += idf * (tf * (K1 + 1)) / denom
            if freshness_weight and isinstance(by_id[doc_id].fields.get("updated_days_ago"), (int, float)):
                days = by_id[doc_id].fields["updated_days_ago"]
                score *= 1 + freshness_weight * math.exp(-max(days, 0) / 90.0)
            scored.append((doc_id, score))
        scored.sort(key=lambda pair: (-pair[1], pair[0]))
        return scored[:limit]
