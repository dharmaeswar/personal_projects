"""Versioned document store with an oplog.

The data the backup agent protects: collections of documents plus an
append-only operation log (oplog). Every write advances a logical clock and
appends a checksummed oplog entry, so a restore can replay the log to any
point in time. All data is in-memory and synthetic; there is no network,
no database server, and no credentials.
"""

import copy
import hashlib
import json


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def entry_checksum(entry):
    """SHA-256 over the entry without its own checksum field."""
    body = {k: v for k, v in entry.items() if k != "checksum"}
    return hashlib.sha256(_canonical(body)).hexdigest()


class StoreError(ValueError):
    """Raised for invalid operations on the store (duplicate insert, missing doc)."""


class DocumentStore:
    """Collections of documents with a checksummed oplog of every write."""

    def __init__(self):
        self.collections = {}
        self.oplog = []
        self._seq = 0
        self._clock = 0  # logical millisecond clock; only moves forward

    @property
    def clock(self):
        return self._clock

    @property
    def last_seq(self):
        return self._seq

    def _tick(self):
        self._clock += 1
        return self._clock

    def _record(self, op, collection, doc_id, doc):
        self._seq += 1
        entry = {
            "seq": self._seq,
            "ts": self._tick(),
            "op": op,
            "collection": collection,
            "doc_id": doc_id,
            "doc": copy.deepcopy(doc) if doc is not None else None,
        }
        entry["checksum"] = entry_checksum(entry)
        self.oplog.append(entry)
        return entry

    def insert(self, collection, doc_id, doc):
        """Insert a new document; raises StoreError if the id already exists."""
        coll = self.collections.setdefault(collection, {})
        if doc_id in coll:
            raise StoreError(f"document {doc_id!r} already exists in {collection!r}")
        stored = copy.deepcopy(doc)
        stored["_id"] = doc_id
        coll[doc_id] = stored
        return self._record("insert", collection, doc_id, stored)

    def update(self, collection, doc_id, fields):
        """Apply field updates; raises StoreError if the document is missing."""
        coll = self.collections.get(collection, {})
        if doc_id not in coll:
            raise StoreError(f"document {doc_id!r} not found in {collection!r}")
        coll[doc_id].update(copy.deepcopy(fields))
        return self._record("update", collection, doc_id, coll[doc_id])

    def delete(self, collection, doc_id):
        """Delete a document; raises StoreError if the document is missing."""
        coll = self.collections.get(collection, {})
        if doc_id not in coll:
            raise StoreError(f"document {doc_id!r} not found in {collection!r}")
        del coll[doc_id]
        return self._record("delete", collection, doc_id, None)

    def get(self, collection, doc_id):
        """Return a copy of a document, or None when it is absent."""
        coll = self.collections.get(collection, {})
        doc = coll.get(doc_id)
        return copy.deepcopy(doc) if doc is not None else None

    def doc_count(self):
        return sum(len(coll) for coll in self.collections.values())

    def snapshot_state(self):
        """Deep copy of the full state plus the log position it covers."""
        return {
            "collections": copy.deepcopy(self.collections),
            "last_seq": self._seq,
            "clock": self._clock,
        }

    def load_state(self, state):
        """Replace the store contents with a previously captured state."""
        self.collections = copy.deepcopy(state["collections"])
        self._seq = state["last_seq"]
        self._clock = state["clock"]
        self.oplog = [e for e in self.oplog if e["seq"] <= self._seq]
