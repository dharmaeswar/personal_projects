"""High-volume write path for the query platform.

Collections Infra reality: reads are only half the job. Agents and users
write rows into databases at high volume, and the write path has to stay
correct under retries and concurrent editors. This module adds that path
on top of QueryPlatformService:

- Batched writes with backpressure: a bounded pending queue. When the
  queue is full, new writes are REJECTED (counted), never silently
  dropped, so the caller can retry or shed load on purpose.
- Idempotent apply: a write is keyed by (tenant, collection, doc id,
  content hash). Replaying the same write is a counted duplicate, not a
  second row — the same at-least-once rule the store already keeps.
- Optimistic concurrency: each row carries a version (1 on first write,
  +1 per successful update). A write may state the version it expects;
  a stale expectation is a counted conflict and the row is left alone,
  so two editors cannot silently overwrite each other.
- Write-ahead log: every applied write is appended to an in-memory log
  (sequence, operation, row, version, hash). replay() rebuilds the
  version map from the log, which is how a restarted writer recovers.

Plain Python only. No broker, queue, or database is called; the module
models the write-path rules a real Collections-style service must keep.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


class BackpressureError(Exception):
    """Raised when the pending write queue is full."""


class WriteConflict(Exception):
    """Raised when a write's expected version no longer matches."""


def _content_hash(fields: dict) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:16]


@dataclass
class WriteRecord:
    tenant: str
    collection: str
    doc_id: str
    fields: dict
    expected_version: int | None = None
    content_hash: str = field(init=False)

    def __post_init__(self):
        self.content_hash = _content_hash(self.fields)


class WritePath:
    """Batched, idempotent, version-checked writes over a platform service."""

    def __init__(self, service, max_pending: int = 100):
        self.service = service
        self.max_pending = max_pending
        self._pending: list[WriteRecord] = []
        self._versions: dict[tuple[str, str, str], int] = {}
        self._applied_hashes: dict[tuple[str, str, str], str] = {}
        self._wal: list[dict] = []
        self._seq = 0
        self._counts = {
            "submitted": 0, "applied": 0, "duplicates": 0,
            "conflicts": 0, "rejected": 0,
        }

    # -- submit --------------------------------------------------------
    def submit(self, tenant: str, collection: str, doc_id: str, fields: dict,
               expected_version: int | None = None) -> str:
        """Queue one write. Returns "queued". Raises BackpressureError when
        the pending queue is full; the write is counted as rejected."""
        if len(self._pending) >= self.max_pending:
            self._counts["rejected"] += 1
            raise BackpressureError(
                f"write queue full ({self.max_pending} pending); retry later")
        self._pending.append(WriteRecord(tenant, collection, doc_id, fields, expected_version))
        self._counts["submitted"] += 1
        return "queued"

    # -- flush ---------------------------------------------------------
    def flush(self) -> dict:
        """Apply every pending write in order. Returns a summary of what
        happened: applied, duplicates skipped, conflicts skipped."""
        applied, duplicates, conflicts = 0, 0, 0
        for rec in self._pending:
            key = (rec.tenant, rec.collection, rec.doc_id)
            if self._applied_hashes.get(key) == rec.content_hash:
                duplicates += 1
                continue
            current = self._versions.get(key, 0)
            if rec.expected_version is not None and rec.expected_version != current:
                conflicts += 1
                continue
            self.service.ingest(rec.tenant, rec.collection, rec.doc_id,
                                rec.fields, upsert=True)
            new_version = current + 1
            self._versions[key] = new_version
            self._applied_hashes[key] = rec.content_hash
            self._seq += 1
            self._wal.append({"seq": self._seq, "op": "upsert",
                              "tenant": rec.tenant, "collection": rec.collection,
                              "doc_id": rec.doc_id, "version": new_version,
                              "hash": rec.content_hash})
            applied += 1
        self._pending = []
        self._counts["applied"] += applied
        self._counts["duplicates"] += duplicates
        self._counts["conflicts"] += conflicts
        return {"applied": applied, "duplicates": duplicates, "conflicts": conflicts}

    # -- recovery ------------------------------------------------------
    def replay(self, wal: list[dict]) -> int:
        """Rebuild the version map from a write-ahead log. Returns the
        number of entries replayed. Rows themselves are re-read from the
        store; the log restores versions and applied hashes."""
        replayed = 0
        for entry in wal:
            key = (entry["tenant"], entry["collection"], entry["doc_id"])
            self._versions[key] = max(self._versions.get(key, 0), entry["version"])
            self._applied_hashes[key] = entry["hash"]
            self._seq = max(self._seq, entry["seq"])
            replayed += 1
        return replayed

    # -- reads ---------------------------------------------------------
    def version(self, tenant: str, collection: str, doc_id: str) -> int:
        return self._versions.get((tenant, collection, doc_id), 0)

    @property
    def wal(self) -> list[dict]:
        return list(self._wal)

    @property
    def pending(self) -> int:
        return len(self._pending)

    def stats(self) -> dict:
        return {**self._counts, "pending": len(self._pending),
                "wal_entries": len(self._wal)}
