"""Local search index: document store + inverted index.

Mirrors the OpenSearch/Elasticsearch model in plain Python: documents are
stored by id, terms from `search_text` map to document ids in an inverted
index, and upserts replace a document (old terms removed, new terms added).
Ranking is simple term-overlap scoring — enough to prove the documents are
findable and that updates and deletes take effect. This is a local model,
not a cluster.
"""

import re

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text):
    return _TOKEN_RE.findall(text.lower())


class SearchIndex:
    def __init__(self):
        self.docs = {}
        self.inverted = {}

    def index_document(self, doc):
        """Index (or re-index) one document, replacing any prior version."""
        doc_id = doc["sku"]
        if doc_id in self.docs:
            self._remove_terms(doc_id, self.docs[doc_id])
        self.docs[doc_id] = doc
        for token in set(tokenize(doc["search_text"])):
            self.inverted.setdefault(token, set()).add(doc_id)

    def _remove_terms(self, doc_id, old_doc):
        for token in set(tokenize(old_doc["search_text"])):
            posting = self.inverted.get(token)
            if posting is not None:
                posting.discard(doc_id)
                if not posting:
                    del self.inverted[token]

    def bulk_index(self, documents):
        """Index a batch; returns the number of documents indexed."""
        for doc in documents:
            self.index_document(doc)
        return len(documents)

    def delete(self, doc_id):
        """Remove a document. Returns True if it existed."""
        if doc_id not in self.docs:
            return False
        self._remove_terms(doc_id, self.docs.pop(doc_id))
        return True

    def search(self, query, top_n=5):
        """Return [(score, doc), ...] ranked by matched-term count, then rating."""
        query_tokens = set(tokenize(query))
        scores = {}
        for token in query_tokens:
            for doc_id in self.inverted.get(token, ()):  # pragma: no branch
                scores[doc_id] = scores.get(doc_id, 0) + 1
        ranked = sorted(
            scores.items(),
            key=lambda item: (item[1], self.docs[item[0]]["rating"]),
            reverse=True,
        )
        return [(score, self.docs[doc_id]) for doc_id, score in ranked[:top_n]]

    def stats(self):
        """Index health snapshot: doc count, vocabulary size, avg terms per doc."""
        total_terms = sum(len(set(tokenize(d["search_text"]))) for d in self.docs.values())
        return {
            "doc_count": len(self.docs),
            "vocabulary_size": len(self.inverted),
            "avg_terms_per_doc": round(total_terms / len(self.docs), 2) if self.docs else 0,
        }
