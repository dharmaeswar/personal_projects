"""Custom ingestion for sources with no managed connector.

When a managed ELT platform has no connector for a source, the fallback is
a small custom extractor: pull records newer than a stored watermark,
dedupe on the record id, quarantine rows that fail validation, and advance
the watermark only past rows that loaded cleanly. The source here is an
in-memory stand-in for a REST API; the extractor logic is the part that
transfers to a real API, file drop, or database reader.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SourceRecord:
    record_id: str
    updated_at: str  # ISO timestamp; compared lexicographically (ISO sort)
    payload: dict = field(default_factory=dict)


class FakeSourceApi:
    """An in-memory source that behaves like a paginated REST API."""

    def __init__(self, records: list):
        self._records = sorted(records, key=lambda r: r.updated_at)

    def fetch_since(self, watermark: str | None, limit: int = 100) -> list:
        """Records newer than the watermark, oldest first, capped at limit."""
        out = [r for r in self._records
               if watermark is None or r.updated_at > watermark]
        return out[:limit]

    def count(self) -> int:
        return len(self._records)


REQUIRED_FIELDS = ("record_id", "updated_at")


def validate_record(record: SourceRecord) -> list:
    """Validation errors for one record; empty means the record is clean."""
    errors = []
    if not record.record_id:
        errors.append("record_id is empty")
    if not record.updated_at:
        errors.append("updated_at is empty")
    return errors


@dataclass
class IngestResult:
    loaded: int
    duplicates_skipped: int
    quarantined: int
    new_watermark: str | None
    quarantine_reasons: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "loaded": self.loaded,
            "duplicates_skipped": self.duplicates_skipped,
            "quarantined": self.quarantined,
            "new_watermark": self.new_watermark,
            "quarantine_reasons": self.quarantine_reasons,
        }


class CustomIngestion:
    """Watermark-based incremental load from a source with no connector."""

    def __init__(self, source: FakeSourceApi, seen_ids: set | None = None):
        self.source = source
        self.seen_ids = set(seen_ids or set())

    def run(self, watermark: str | None, limit: int = 100) -> IngestResult:
        fetched = self.source.fetch_since(watermark, limit=limit)
        loaded = 0
        duplicates = 0
        quarantined = 0
        reasons = []
        new_watermark = watermark
        for record in fetched:
            errors = validate_record(record)
            if errors:
                quarantined += 1
                reasons.append(
                    f"record {record.record_id or '?'}: " + "; ".join(errors)
                )
                continue
            if record.record_id in self.seen_ids:
                duplicates += 1
                continue
            self.seen_ids.add(record.record_id)
            loaded += 1
            if new_watermark is None or record.updated_at > new_watermark:
                new_watermark = record.updated_at
        return IngestResult(
            loaded=loaded,
            duplicates_skipped=duplicates,
            quarantined=quarantined,
            new_watermark=new_watermark,
            quarantine_reasons=reasons,
        )
