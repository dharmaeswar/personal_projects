"""NoSQL-style operational store.

A document store with key-value access, a secondary index on store_id, and
TTL expiry — the shape of a NoSQL operational store (e.g. a key-value /
document database) used to serve low-latency reads to applications. SQLite
stands in for the NoSQL platform locally; no real NoSQL cluster is called.
"""

import json
import sqlite3
from datetime import datetime, timedelta


class OperationalStore:
    """Collection -> key -> JSON document, with TTL and a store_id index."""

    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS docs ("
            "collection TEXT, key TEXT, doc TEXT, store_id TEXT, "
            "updated_at TEXT, expires_at TEXT, "
            "PRIMARY KEY (collection, key))"
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_store ON docs (collection, store_id)"
        )
        self.conn.commit()

    def put(self, collection, key, doc, store_id=None, ttl_days=None, now=None):
        now = now or datetime.utcnow()
        expires = None
        if ttl_days is not None:
            expires = (now + timedelta(days=ttl_days)).isoformat()
        self.conn.execute(
            "INSERT OR REPLACE INTO docs VALUES (?, ?, ?, ?, ?, ?)",
            (
                collection,
                key,
                json.dumps(doc),
                store_id,
                now.isoformat(),
                expires,
            ),
        )
        self.conn.commit()

    def get(self, collection, key, now=None):
        now = now or datetime.utcnow()
        row = self.conn.execute(
            "SELECT doc, expires_at FROM docs WHERE collection = ? AND key = ?",
            (collection, key),
        ).fetchone()
        if row is None:
            return None
        doc_json, expires_at = row
        if expires_at and pd_now(now) > pd_now(expires_at):
            return None
        return json.loads(doc_json)

    def find_by_store(self, collection, store_id):
        rows = self.conn.execute(
            "SELECT doc FROM docs WHERE collection = ? AND store_id = ?",
            (collection, store_id),
        ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def sweep_expired(self, now=None):
        """Delete expired documents. Returns the number removed."""
        now = now or datetime.utcnow()
        cur = self.conn.execute(
            "DELETE FROM docs WHERE expires_at IS NOT NULL AND expires_at < ?",
            (now.isoformat(),),
        )
        self.conn.commit()
        return cur.rowcount

    def count(self, collection):
        row = self.conn.execute(
            "SELECT COUNT(*) FROM docs WHERE collection = ?", (collection,)
        ).fetchone()
        return row[0]


def pd_now(value):
    """Parse an ISO timestamp (or pass a datetime through)."""
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)
