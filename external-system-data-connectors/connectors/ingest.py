"""Batch import, CDC, interactive-query pushdown, and idempotent writeback.

Mirrors Debezium-style change data capture (insert / update / delete
with before/after images ordered by log sequence number) and the
import / export / writeback surface of a data-platform connector.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ChangeEvent:
    """One CDC event: op c/u/d, key, before/after row images, LSN order."""

    op: str  # "c" insert, "u" update, "d" delete
    table: str
    key: str
    before: dict | None
    after: dict | None
    lsn: int
    ts: int

    def __post_init__(self):
        if self.op not in ("c", "u", "d"):
            raise ValueError(f"CDC op must be c/u/d, got {self.op!r}")
        if self.op == "c" and self.after is None:
            raise ValueError("insert event needs an after image")
        if self.op == "d" and self.before is None:
            raise ValueError("delete event needs a before image")


class CDCLog:
    """Append-only ordered log of change events for one table."""

    def __init__(self, table: str):
        self.table = table
        self._events: list[ChangeEvent] = []
        self._next_lsn = 1

    def append(self, op: str, key: str, before, after, ts: int) -> ChangeEvent:
        event = ChangeEvent(
            op=op, table=self.table, key=key,
            before=before, after=after, lsn=self._next_lsn, ts=ts,
        )
        self._next_lsn += 1
        self._events.append(event)
        return event

    def read_since(self, lsn: int) -> list[ChangeEvent]:
        """All events strictly after the given LSN, in order."""
        return [e for e in self._events if e.lsn > lsn]

    @property
    def latest_lsn(self) -> int:
        return self._next_lsn - 1


class BatchImporter:
    """Batched import with per-key dedupe, so re-runs are safe."""

    def __init__(self, key_field: str):
        self.key_field = key_field
        self.seen_keys: set = set()
        self.imported = 0
        self.duplicates = 0

    def import_rows(self, rows: list[dict], batch_size: int = 100) -> list[list[dict]]:
        """Split rows into batches, dropping rows already imported."""
        batches: list[list[dict]] = []
        batch: list[dict] = []
        for row in rows:
            key = row[self.key_field]
            if key in self.seen_keys:
                self.duplicates += 1
                continue
            self.seen_keys.add(key)
            batch.append(row)
            self.imported += 1
            if len(batch) == batch_size:
                batches.append(batch)
                batch = []
        if batch:
            batches.append(batch)
        return batches


class WritebackWriter:
    """Idempotent writeback: an idempotency key is honoured exactly once."""

    def __init__(self):
        self._used_keys: set[str] = set()
        self.accepted = 0
        self.duplicates = 0

    def write(self, records: list[dict], idempotency_key: str) -> dict:
        if idempotency_key in self._used_keys:
            self.duplicates += len(records)
            return {"accepted": 0, "duplicates": len(records)}
        self._used_keys.add(idempotency_key)
        self.accepted += len(records)
        return {"accepted": len(records), "duplicates": 0}


def pushdown_filter(rows: list[dict], field: str, value) -> list[dict]:
    """Interactive-query pushdown: filter at the source, not after import."""
    return [row for row in rows if row.get(field) == value]
