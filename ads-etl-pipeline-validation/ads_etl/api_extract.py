"""Paginated API extraction into bronze (added Dec 6, 2026, for the
AbbVie Associate Data Engineer II role, which lists "interacting with
APIs to extract data" as a preferred qualification).

A source API rarely hands over a whole dataset in one call: it pages,
it rate-limits, and a retry can re-deliver a page you already saw.
This module models that contract in plain Python (standard library
only, no network) so the extraction logic is testable:

- ``SimulatedAdApi`` — a deterministic stand-in for a paginated source
  API over the seeded event data. Pages are served by cursor, one page
  can be made to fail transiently exactly once, and a record can be
  repeated across a page boundary, the way an at-least-once API does.
- ``extract_all`` — walks the cursor chain, retries transient failures
  with exponential backoff, drops malformed records with a count
  instead of crashing the run, and deduplicates by ``event_id`` so a
  re-delivered page can never double-load bronze. It returns the kept
  records plus an extraction report whose counts reconcile:
  received = kept + duplicates skipped + malformed skipped.
- ``load_extracted_into_bronze`` — hands the extracted events to the
  existing ``load_bronze`` loader, so API data enters the same bronze
  -> silver -> gold path (and the same quality checks) as any other
  source. Nothing here claims a live API: the source is simulated, and
  the tests prove the retry / dedup / resume behaviour, not a vendor.

A failed page is retried; a malformed page (wrong shape) is not — it
is a bug in the source contract, not a transient fault, so it raises
``ApiResponseError`` immediately instead of burning retries.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .data import EVENT_FIELDS
from .pipeline import connect, load_bronze

DEFAULT_PAGE_SIZE = 50


class TransientApiError(Exception):
    """A retryable failure: timeout, 429, or 5xx from the source API."""


class ApiResponseError(Exception):
    """A non-retryable failure: the page is not shaped like the contract."""


@dataclass
class Page:
    records: list[dict]
    next_cursor: str | None


@dataclass
class ExtractionReport:
    pages_fetched: int = 0
    records_received: int = 0
    records_kept: int = 0
    duplicates_skipped: int = 0
    malformed_skipped: int = 0
    retries: int = 0

    def as_dict(self) -> dict:
        return {
            "pages_fetched": self.pages_fetched,
            "records_received": self.records_received,
            "records_kept": self.records_kept,
            "duplicates_skipped": self.duplicates_skipped,
            "malformed_skipped": self.malformed_skipped,
            "retries": self.retries,
        }

    def reconciles(self) -> bool:
        """received must equal kept + duplicates + malformed, always."""
        return (
            self.records_received
            == self.records_kept
            + self.duplicates_skipped
            + self.malformed_skipped
        )


class SimulatedAdApi:
    """Deterministic paginated source API over a fixed record list.

    ``fail_page_once`` names a page index (0-based) that raises
    ``TransientApiError`` on its first fetch and succeeds after that.
    ``duplicate_across_boundary`` repeats the last record of page 0 at
    the head of page 1, modelling an at-least-once re-delivery.
    ``fail_always`` makes every fetch raise (for the exhaustion test).
    """

    def __init__(
        self,
        records: list[dict],
        page_size: int = DEFAULT_PAGE_SIZE,
        fail_page_once: int | None = None,
        duplicate_across_boundary: bool = False,
        fail_always: bool = False,
    ) -> None:
        if page_size < 1:
            raise ValueError("page_size must be >= 1")
        self._records = list(records)
        self._page_size = page_size
        self._fail_page_once = fail_page_once
        self._failed_pages: set[int] = set()
        self._duplicate = duplicate_across_boundary
        self._fail_always = fail_always

    def fetch_page(self, cursor: str | None = None) -> Page:
        offset = int(cursor) if cursor is not None else 0
        if offset < 0 or offset > len(self._records):
            raise ApiResponseError(f"cursor out of range: {cursor!r}")
        page_index = offset // self._page_size
        if self._fail_always:
            raise TransientApiError(f"simulated outage on page {page_index}")
        if self._fail_page_once == page_index and page_index not in self._failed_pages:
            self._failed_pages.add(page_index)
            raise TransientApiError(f"simulated transient failure on page {page_index}")
        end = min(offset + self._page_size, len(self._records))
        records = list(self._records[offset:end])
        if self._duplicate and page_index == 1 and offset > 0:
            records = [self._records[offset - 1]] + records
        next_cursor = str(end) if end < len(self._records) else None
        return Page(records=records, next_cursor=next_cursor)


def _is_malformed(record: object) -> bool:
    """A record is malformed unless it is a dict with every event field
    present and a non-empty string event_id."""
    if not isinstance(record, dict):
        return True
    if not all(field in record for field in EVENT_FIELDS):
        return True
    event_id = record.get("event_id")
    return not isinstance(event_id, str) or not event_id


def extract_all(
    api: SimulatedAdApi,
    *,
    start_cursor: str | None = None,
    max_retries: int = 3,
    backoff_base_seconds: float = 0.5,
    sleep=time.sleep,
) -> tuple[list[dict], ExtractionReport]:
    """Pull every page from ``api`` into a deduplicated record list.

    Retries a transient failure up to ``max_retries`` times per page,
    waiting ``backoff_base_seconds * 2**attempt`` between tries. A page
    that still fails after its retries raises ``TransientApiError`` and
    the extraction stops — partial data is never silently accepted.
    Malformed records are counted and skipped; records whose
    ``event_id`` was already kept are counted as duplicates and skipped.
    """
    if max_retries < 0:
        raise ValueError("max_retries must be >= 0")
    kept: list[dict] = []
    seen_ids: set[str] = set()
    report = ExtractionReport()
    cursor = start_cursor
    while True:
        page = _fetch_page_with_retry(
            api, cursor, max_retries, backoff_base_seconds, sleep, report
        )
        if not isinstance(page, Page) or not isinstance(page.records, list):
            raise ApiResponseError("page is not shaped like the contract")
        report.pages_fetched += 1
        for record in page.records:
            report.records_received += 1
            if _is_malformed(record):
                report.malformed_skipped += 1
                continue
            event_id = record["event_id"]
            if event_id in seen_ids:
                report.duplicates_skipped += 1
                continue
            seen_ids.add(event_id)
            kept.append(record)
        report.records_kept = len(kept)
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    assert report.reconciles(), report.as_dict()
    return kept, report


def _fetch_page_with_retry(
    api: SimulatedAdApi,
    cursor: str | None,
    max_retries: int,
    backoff_base_seconds: float,
    sleep,
    report: ExtractionReport,
) -> Page:
    attempt = 0
    while True:
        try:
            return api.fetch_page(cursor)
        except TransientApiError:
            if attempt >= max_retries:
                raise
            sleep(backoff_base_seconds * (2**attempt))
            report.retries += 1
            attempt += 1


def load_extracted_into_bronze(
    db_path: str,
    campaigns: list[dict],
    ads: list[dict],
    events: list[dict],
) -> None:
    """Load API-extracted events into bronze through the normal loader.

    The extracted rows enter the same bronze table — and therefore the
    same silver quality checks, quarantine, and gold build — as any
    other source. The database file is replaced when it already exists
    so a re-run never double-loads.
    """
    from pathlib import Path

    path = Path(db_path)
    if path.exists():
        path.unlink()
    conn = connect(path)
    try:
        load_bronze(conn, campaigns, ads, events)
    finally:
        conn.close()
