"""A small in-memory vector store with JSON persistence.

Documents are stored with their embedding and metadata, searched by cosine
similarity, and persisted to a JSON file so an index built once can be
reloaded without re-embedding. This is the local stand-in for a vector
database (pgvector / Pinecone / Qdrant / FAISS); the ``add`` / ``search``
interface is what a real vector store would back.
"""

import json

from .embeddings import cosine, embed


class VectorStore:
    """id -> (vector, metadata) store searched by cosine similarity."""

    def __init__(self):
        self._docs = {}

    def __len__(self):
        return len(self._docs)

    def add(self, doc_id, text, metadata=None):
        """Embed ``text`` and store it under ``doc_id`` (overwrites)."""
        if not doc_id:
            raise ValueError("doc_id must be non-empty")
        meta = dict(metadata or {})
        meta.setdefault("text", text)
        self._docs[doc_id] = (embed(text), meta)
        return doc_id

    def add_many(self, docs):
        """Add an iterable of (doc_id, text, metadata) triples."""
        return [self.add(doc_id, text, meta) for doc_id, text, meta in docs]

    def search(self, query, top_k=3, min_score=0.10):
        """Return the top_k (doc_id, score, metadata) by cosine similarity.

        Documents scoring below ``min_score`` are dropped: a hashed
        embedding can share one bucket with an unrelated token, so a tiny
        score is noise, not a match. An unrelated query returns [] instead
        of noise. Ties break by doc_id for determinism.
        """
        if top_k <= 0:
            raise ValueError("top_k must be positive")
        qvec = embed(query)
        scored = []
        for doc_id, (vec, meta) in self._docs.items():
            score = cosine(qvec, vec)
            if score >= min_score:
                scored.append((doc_id, score, meta))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:top_k]

    def get(self, doc_id):
        """Return the metadata for ``doc_id`` or None."""
        entry = self._docs.get(doc_id)
        return None if entry is None else entry[1]

    def save(self, path):
        """Persist vectors + metadata to a JSON file."""
        payload = {
            doc_id: {"vector": vec, "metadata": meta}
            for doc_id, (vec, meta) in self._docs.items()
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)

    @classmethod
    def load(cls, path):
        """Reload a store saved with :meth:`save`."""
        with open(path, encoding="utf-8") as fh:
            payload = json.load(fh)
        store = cls()
        for doc_id, entry in payload.items():
            store._docs[doc_id] = (entry["vector"], entry["metadata"])
        return store
