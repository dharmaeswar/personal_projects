"""Retrieval for the workbench: TF-IDF passage ranking plus a deterministic
hashed-embedding stand-in.

No live model or embedding service is called. The "embedding" is a hashed
bag-of-words vector (token -> md5 bucket), normalised to unit length, so
cosine similarity is reproducible offline. It is a baseline, not a trained
embedding model, and the README says so.
"""

import hashlib
import math
import re

from .corpus import DOCUMENTS

_TOKEN_RE = re.compile(r"[a-z0-9]+")
EMBED_DIM = 64
MAX_PASSAGE_WORDS = 60

# Common words carry no topic signal; scoring them lets an unrelated question
# match a random passage. They are ignored when scoring a query.
STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "what", "how", "why", "when", "where", "who", "whom", "which",
    "does", "do", "did", "can", "could", "should", "would", "will",
    "in", "on", "of", "to", "and", "or", "for", "with", "by", "at",
    "from", "it", "its", "this", "that", "these", "those", "as", "not",
    "about", "say", "says", "tell", "me", "please", "i", "you",
}


def tokenize(text):
    return _TOKEN_RE.findall(text.lower())


def chunk_document(doc):
    """Split a document into sentence-aware passages of at most ~60 words."""
    sentences = re.split(r"(?<=[.!?])\s+", doc["text"].strip())
    passages = []
    current = []
    current_words = 0
    for sentence in sentences:
        words = len(sentence.split())
        if current and current_words + words > MAX_PASSAGE_WORDS:
            passages.append(" ".join(current))
            current, current_words = [], 0
        current.append(sentence)
        current_words += words
    if current:
        passages.append(" ".join(current))
    return [
        {"doc_id": doc["id"], "title": doc["title"], "kind": doc["kind"], "text": p}
        for p in passages
    ]


def all_passages():
    out = []
    for doc in DOCUMENTS:
        out.extend(chunk_document(doc))
    return out


def _idf(passages):
    doc_count = len(passages)
    df = {}
    for passage in passages:
        for token in set(tokenize(passage["text"])):
            df[token] = df.get(token, 0) + 1
    return {t: math.log((doc_count + 1) / (c + 1)) + 1.0 for t, c in df.items()}


def search(query, top_k=3):
    """Rank passages by TF-IDF-weighted token overlap with the query."""
    passages = all_passages()
    idf = _idf(passages)
    query_tokens = [t for t in tokenize(query) if t not in STOPWORDS]
    scored = []
    for passage in passages:
        tokens = tokenize(passage["text"])
        tf = {}
        for token in tokens:
            tf[token] = tf.get(token, 0) + 1
        score = 0.0
        for token in set(query_tokens):
            if token in tf:
                score += tf[token] * idf.get(token, 1.0)
        # Small bonus when the query shares a rare token with the passage.
        scored.append((score, passage))
    scored.sort(key=lambda item: item[0], reverse=True)
    results = []
    for score, passage in scored[:top_k]:
        if score <= 0:
            continue
        results.append({"score": round(score, 3), "passage": passage})
    return results


def embed(text, dim=EMBED_DIM):
    """Deterministic hashed bag-of-words embedding, unit-normalised."""
    vector = [0.0] * dim
    for token in tokenize(text):
        bucket = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16) % dim
        vector[bucket] += 1.0
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))


def search_by_embedding(query, top_k=3):
    """Rank passages by cosine similarity of hashed embeddings."""
    query_vec = embed(query)
    scored = []
    for passage in all_passages():
        score = cosine(query_vec, embed(passage["text"]))
        scored.append((score, passage))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {"score": round(score, 3), "passage": passage}
        for score, passage in scored[:top_k]
        if score > 0
    ]
