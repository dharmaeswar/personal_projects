"""Tests for the paginated API extraction module (ads_etl/api_extract.py).

The source API is simulated and deterministic: no network, no real
vendor. The tests prove the extraction contract — pagination, retry
with backoff, dedup of re-delivered pages, malformed-record handling,
resume from a cursor, and that extracted rows flow through the normal
bronze -> silver path.
"""

from __future__ import annotations

import pytest

from ads_etl.api_extract import (
    ApiResponseError,
    SimulatedAdApi,
    TransientApiError,
    extract_all,
)
from ads_etl.data import EVENT_FIELDS, generate_all
from ads_etl.pipeline import build_silver, connect, load_bronze


def _record(i: int, **overrides) -> dict:
    row = {
        "event_id": f"E{i:04d}",
        "ad_id": "AD0001",
        "campaign_id": "C001",
        "event_ts": "2026-10-05T10:00:00",
        "impressions": 100,
        "clicks": 5,
        "cpc_usd": 1.00,
        "spend_usd": 5.00,
    }
    row.update(overrides)
    return row


def test_pagination_collects_all_records_in_order():
    records = [_record(i) for i in range(12)]
    api = SimulatedAdApi(records, page_size=5)
    kept, report = extract_all(api, sleep=lambda _: None)
    assert [r["event_id"] for r in kept] == [f"E{i:04d}" for i in range(12)]
    assert report.pages_fetched == 3
    assert report.records_kept == 12
    assert report.reconciles()


def test_transient_failure_on_a_page_is_retried_and_succeeds():
    records = [_record(i) for i in range(10)]
    api = SimulatedAdApi(records, page_size=5, fail_page_once=1)
    kept, report = extract_all(api, sleep=lambda _: None)
    assert len(kept) == 10
    assert report.retries == 1
    assert report.pages_fetched == 2
    assert report.reconciles()


def test_backoff_delays_grow_between_retries():
    records = [_record(i) for i in range(5)]
    api = SimulatedAdApi(records, page_size=5)
    # Fail the same page twice: wrap fetch_page to fail on first two calls.
    calls = {"n": 0}
    real_fetch = api.fetch_page

    def flaky(cursor=None):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise TransientApiError("flaky")
        return real_fetch(cursor)

    api.fetch_page = flaky
    sleeps: list[float] = []
    kept, report = extract_all(
        api, max_retries=3, backoff_base_seconds=0.5, sleep=sleeps.append
    )
    assert len(kept) == 5
    assert sleeps == [0.5, 1.0]
    assert report.retries == 2


def test_persistent_failure_raises_after_max_retries():
    records = [_record(i) for i in range(5)]
    api = SimulatedAdApi(records, page_size=5, fail_always=True)
    with pytest.raises(TransientApiError):
        extract_all(api, max_retries=2, sleep=lambda _: None)


def test_duplicate_across_page_boundary_is_kept_once():
    records = [_record(i) for i in range(10)]
    api = SimulatedAdApi(
        records, page_size=5, duplicate_across_boundary=True
    )
    kept, report = extract_all(api, sleep=lambda _: None)
    assert len(kept) == 10
    assert report.records_received == 11
    assert report.duplicates_skipped == 1
    assert report.reconciles()


def test_duplicate_event_id_inside_one_page_is_kept_once():
    records = [_record(1), _record(1), _record(2)]
    api = SimulatedAdApi(records, page_size=10)
    kept, report = extract_all(api, sleep=lambda _: None)
    assert [r["event_id"] for r in kept] == ["E0001", "E0002"]
    assert report.duplicates_skipped == 1


def test_malformed_records_are_skipped_and_counted():
    good = _record(1)
    missing_field = {k: v for k, v in _record(2).items() if k != "spend_usd"}
    empty_id = _record(3, event_id="")
    not_a_dict = "not-a-record"
    records = [good, missing_field, empty_id, not_a_dict, _record(4)]
    api = SimulatedAdApi(records, page_size=10)
    kept, report = extract_all(api, sleep=lambda _: None)
    assert [r["event_id"] for r in kept] == ["E0001", "E0004"]
    assert report.malformed_skipped == 3
    assert report.records_received == 5
    assert report.reconciles()


def test_malformed_page_shape_raises_without_retry():
    api = SimulatedAdApi([_record(1)], page_size=10)
    api.fetch_page = lambda cursor=None: object()  # type: ignore[assignment]
    with pytest.raises(ApiResponseError):
        extract_all(api, sleep=lambda _: None)


def test_resume_from_a_cursor_skips_earlier_pages():
    records = [_record(i) for i in range(10)]
    api = SimulatedAdApi(records, page_size=5)
    kept, report = extract_all(api, start_cursor="5", sleep=lambda _: None)
    assert [r["event_id"] for r in kept] == [f"E{i:04d}" for i in range(5, 10)]
    assert report.pages_fetched == 1


def test_empty_source_returns_empty_report():
    api = SimulatedAdApi([], page_size=5)
    kept, report = extract_all(api, sleep=lambda _: None)
    assert kept == []
    assert report.pages_fetched == 1
    assert report.records_received == 0
    assert report.reconciles()


def test_page_size_one_still_collects_everything():
    records = [_record(i) for i in range(4)]
    api = SimulatedAdApi(records, page_size=1)
    kept, report = extract_all(api, sleep=lambda _: None)
    assert len(kept) == 4
    assert report.pages_fetched == 4


def test_negative_max_retries_is_rejected():
    api = SimulatedAdApi([_record(1)], page_size=5)
    with pytest.raises(ValueError):
        extract_all(api, max_retries=-1, sleep=lambda _: None)


def test_extracted_events_flow_through_bronze_to_silver(tmp_path):
    data = generate_all()
    campaigns, ads = data["campaigns"], data["ads"]
    api = SimulatedAdApi(data["events"], page_size=50, fail_page_once=1)
    events, report = extract_all(api, sleep=lambda _: None)
    # The seeded 254 rows include 3 planted duplicate event_ids; the
    # extractor dedups them, so 251 reach bronze and 11 are quarantined
    # (14 planted bad rows minus the 3 duplicates already removed).
    assert len(events) == 251
    assert report.duplicates_skipped == 3
    assert report.retries == 1
    db_path = tmp_path / "api.db"
    conn = connect(db_path)
    try:
        load_bronze(conn, campaigns, ads, events)
        silver, quarantine, _lineage = build_silver(conn, events, ads, campaigns)
    finally:
        conn.close()
    # Same seeded outcome as the batch path: 240 clean, 11 quarantined.
    assert len(silver) == 240
    assert len(quarantine) == 11
    assert all(f in silver[0] for f in EVENT_FIELDS)
