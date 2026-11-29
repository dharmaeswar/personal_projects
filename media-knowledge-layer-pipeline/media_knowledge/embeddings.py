"""Deterministic TF-IDF embeddings + in-memory vector store.

This stands in for a production embedding model and vector database: the
ranking math (TF-IDF weighting, cosine similarity) is the same shape, but
everything runs offline with no model download and no API call. Each
document is a title's synopsis + genre + kind + talent names, so retrieval
is grounded in the catalog itself.
"""

import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[a-z0-9]+")

# Generic words that carry no catalog meaning; dropped from both documents
# and queries so a question like "what is the plot of a film about X" is
# judged on X, not on the word "film".
STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "what", "which", "who",
    "does", "do", "did", "about", "of", "in", "on", "for", "to", "and",
    "or", "with", "by", "it", "its", "this", "that", "film", "movie",
    "show", "series", "plot", "title", "titles", "hold", "holds", "appear",
    "us",
}


def tokenize(text):
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


class VectorStore:
    def __init__(self):
        self.docs = {}       # doc_id -> {"text": ..., "meta": {...}}
        self.vectors = {}    # doc_id -> {term: tfidf}
        self.idf = {}

    def add(self, doc_id, text, meta=None):
        self.docs[doc_id] = {"text": text, "meta": meta or {}}

    def build(self):
        """Compute IDF over the corpus, then TF-IDF vectors per document."""
        df = Counter()
        tokenized = {}
        for doc_id, doc in self.docs.items():
            tokens = tokenize(doc["text"])
            tokenized[doc_id] = tokens
            for term in set(tokens):
                df[term] += 1
        n = len(self.docs)
        self.idf = {term: math.log((1 + n) / (1 + count)) + 1.0
                    for term, count in df.items()}
        for doc_id, tokens in tokenized.items():
            counts = Counter(tokens)
            total = len(tokens)
            self.vectors[doc_id] = {
                term: (count / total) * self.idf[term]
                for term, count in counts.items()
            }

    @staticmethod
    def _cosine(a, b):
        dot = sum(a.get(t, 0.0) * v for t, v in b.items())
        na = math.sqrt(sum(v * v for v in a.values()))
        nb = math.sqrt(sum(v * v for v in b.values()))
        if na == 0 or nb == 0:
            return 0.0
        return dot / (na * nb)

    def search(self, query, top_k=5):
        """Rank documents by cosine similarity to the query. Returns [(doc_id, score)].

        A document only ranks if it shares at least two distinct query terms
        (or every query term, when the query has just one) — so a question
        whose only overlap is one generic word cannot produce a false hit.
        """
        qtokens = tokenize(query)
        if not qtokens or not self.vectors:
            return []
        counts = Counter(qtokens)
        qvec = {term: (count / len(qtokens)) * self.idf.get(term, math.log(len(self.docs) + 1) + 1.0)
                for term, count in counts.items()}
        needed = min(2, len(set(qtokens)))
        scored = []
        for doc_id, vec in self.vectors.items():
            matched = len(set(qvec) & set(vec))
            if matched < needed:
                continue
            scored.append((doc_id, self._cosine(qvec, vec)))
        scored.sort(key=lambda item: item[1], reverse=True)
        return [(doc_id, round(score, 4)) for doc_id, score in scored[:top_k] if score > 0]


def build_title_store(titles, credits, talent_a):
    """One document per title: synopsis + genre + kind + credited talent names."""
    people = {p["person_id"]: p["name"] for p in talent_a}
    by_title = {}
    for title_id, person_id, _role in credits:
        by_title.setdefault(title_id, []).append(people.get(person_id, ""))
    store = VectorStore()
    for t in titles:
        text = " ".join([t["title"], t["synopsis"], t["genre"], t["kind"]] + by_title.get(t["title_id"], []))
        store.add(t["title_id"], text, {"title": t["title"], "genre": t["genre"], "year": t["year"]})
    store.build()
    return store
