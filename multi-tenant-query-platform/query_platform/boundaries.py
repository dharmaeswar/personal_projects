"""Microservice boundaries: one writer, many readers.

A Collections-style platform is not one service: the write side and the
read side scale and fail differently, so they are split with a hard rule —
the write service is the ONLY writer. The read service holds no write
method at all, so a query path can never mutate a row by accident.

- WriteService owns schema definition and ingest (single writes and the
  batched WritePath). It is the only path that touches the store or index
  for writes.
- ReadService exposes queries and health only, over the same shared core
  (registry, store, index). Writes made through WriteService are visible
  to ReadService immediately, because both share the core — the split is
  about ownership and API surface, not about copying data.

In a real deployment these would be separate processes behind an API
boundary with the write-ahead log as the replication channel; here the
shared core stands in for that channel so the boundary rule can be
tested end to end in plain Python.
"""

from __future__ import annotations

from .writes import WritePath


class WriteService:
    """The only writer. Owns schemas and ingest."""

    def __init__(self, core, max_pending: int = 100):
        self._core = core
        self._write_path = WritePath(core, max_pending=max_pending)

    def define_schema(self, tenant, collection, fields):
        return self._core.define_schema(tenant, collection, fields)

    def ingest(self, tenant, collection, doc_id, fields, upsert: bool = False):
        return self._core.ingest(tenant, collection, doc_id, fields, upsert=upsert)

    def submit_write(self, tenant, collection, doc_id, fields,
                     expected_version: int | None = None):
        return self._write_path.submit(tenant, collection, doc_id, fields, expected_version)

    def flush_writes(self):
        return self._write_path.flush()

    def write_stats(self):
        return self._write_path.stats()

    def row_version(self, tenant, collection, doc_id):
        return self._write_path.version(tenant, collection, doc_id)


class ReadService:
    """Read-only. Queries and health; no write method exists on this class."""

    def __init__(self, core):
        self._core = core

    def query(self, tenant, collection, query):
        return self._core.query(tenant, collection, query)

    def health(self):
        return self._core.health()


def split(core):
    """Split one platform core into (write_service, read_service)."""
    return WriteService(core), ReadService(core)
