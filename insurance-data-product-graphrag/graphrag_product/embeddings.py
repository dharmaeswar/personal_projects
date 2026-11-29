"""Deterministic TF-IDF embeddings + cosine search (the vector side).

Plain-Python TF-IDF over sentence chunks, no model downloads and no API
calls. Stopwords are filtered and a two-term-overlap rule prevents one
generic word from producing a false hit. Scores are cosine similarities
on L2-normalised vectors, so runs are fully reproducible.
"""

import math
import re
from collections import Counter

STOPWORDS = set(
    "a an the and or of to in on for with is are was were be by at as it its "
    "this that these those from per up after before when what which who how "
    "do does did not no yes only also than then".split()
)

TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def tokenize(text):
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


def chunk_doc(doc):
    """Split a document into sentence chunks with stable citation ids."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", doc["text"]) if s.strip()]
    return [
        {"chunk_id": f"{doc['doc_id']}#chunk-{i}", "doc_id": doc["doc_id"],
         "text": s, "source": doc["source"], "owner": doc["owner"]}
        for i, s in enumerate(sentences)
    ]


class VectorStore:
    def __init__(self, docs):
        self.chunks = [c for doc in docs for c in chunk_doc(doc)]
        self.idf = {}
        self.vectors = []
        self._build()

    def _build(self):
        doc_freq = Counter()
        tokenized = []
        for chunk in self.chunks:
            tokens = set(tokenize(chunk["text"]))
            tokenized.append(tokens)
            for tok in tokens:
                doc_freq[tok] += 1
        n = len(self.chunks)
        self.idf = {t: math.log((1 + n) / (1 + df)) + 1.0 for t, df in doc_freq.items()}
        for chunk, tokens in zip(self.chunks, tokenized):
            counts = Counter(tokenize(chunk["text"]))
            vec = {t: counts[t] * self.idf[t] for t in counts if t in self.idf}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.vectors.append({t: v / norm for t, v in vec.items()})

    def search(self, query, k=3):
        """Return top-k chunks by cosine similarity, with a 2-term overlap floor."""
        query_tokens = set(tokenize(query))
        q_counts = Counter(tokenize(query))
        q_vec = {t: q_counts[t] * self.idf.get(t, 0.0) for t in q_counts if t in self.idf}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0
        q_vec = {t: v / q_norm for t, v in q_vec.items()}
        scored = []
        for chunk, vec in zip(self.chunks, self.vectors):
            overlap = len(query_tokens & set(vec))
            if overlap < 2:
                continue
            score = sum(q_vec.get(t, 0.0) * vec.get(t, 0.0) for t in q_vec)
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda s: -s[0])
        return [{"score": round(s, 4), **c} for s, c in scored[:k]]
