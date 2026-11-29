"""In-memory document store.

A tiny document store with named collections, modelled on the way a NoSQL
store (for example DynamoDB) holds schemaless documents: each record is a
plain dict with an ``id`` key, and collections are independent. It is
deliberately in-memory and single-process: it stands in for a real NoSQL
database in this portfolio project, and the README says so plainly.
"""

import itertools


class DocumentStore:
    """Named collections of dict documents with auto-generated ids."""

    def __init__(self):
        self._collections = {}
        self._counters = {}

    def _collection(self, name):
        return self._collections.setdefault(name, {})

    def insert(self, collection, document):
        """Insert a document, assign it an id, return the stored copy."""
        counter = self._counters.setdefault(collection, itertools.count(1))
        doc = dict(document)
        doc["id"] = f"{collection}-{next(counter)}"
        self._collection(collection)[doc["id"]] = doc
        return dict(doc)

    def get(self, collection, doc_id):
        """Return a copy of the document, or None when it does not exist."""
        doc = self._collection(collection).get(doc_id)
        return dict(doc) if doc is not None else None

    def update(self, collection, doc_id, changes):
        """Apply changes to a document; return the updated copy or None."""
        doc = self._collection(collection).get(doc_id)
        if doc is None:
            return None
        doc.update(changes)
        return dict(doc)

    def list(self, collection):
        """Return copies of every document in the collection."""
        return [dict(d) for d in self._collection(collection).values()]

    def find(self, collection, **filters):
        """Return copies of documents whose fields match every filter."""
        out = []
        for doc in self._collection(collection).values():
            if all(doc.get(k) == v for k, v in filters.items()):
                out.append(dict(doc))
        return out
