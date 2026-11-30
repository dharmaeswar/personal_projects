"""Tests for the batched write path: backpressure, idempotency, conflicts, WAL."""
import pytest

from query_platform import FieldDef, QueryPlatformService
from query_platform.writes import BackpressureError, WritePath


def _svc():
    svc = QueryPlatformService()
    svc.define_schema("acme", "rows", [
        FieldDef("title", "string", required=True),
        FieldDef("status", "string", required=True),
        FieldDef("amount", "number", required=True),
    ])
    return svc


def test_batch_flush_applies_all_and_versions_rows():
    path = WritePath(_svc(), max_pending=10)
    for i in range(5):
        path.submit("acme", "rows", f"r{i}",
                    {"title": f"row {i}", "status": "open", "amount": i})
    assert path.flush() == {"applied": 5, "duplicates": 0, "conflicts": 0}
    assert path.version("acme", "rows", "r2") == 1
    assert path.service.store.count("acme", "rows") == 5


def test_duplicate_write_is_skipped_not_duplicated():
    svc = _svc()
    path = WritePath(svc, max_pending=10)
    fields = {"title": "same", "status": "open", "amount": 1}
    path.submit("acme", "rows", "r1", fields)
    path.flush()
    path.submit("acme", "rows", "r1", fields)
    assert path.flush() == {"applied": 0, "duplicates": 1, "conflicts": 0}
    assert svc.store.count("acme", "rows") == 1


def test_stale_expected_version_is_a_conflict_and_row_is_untouched():
    svc = _svc()
    path = WritePath(svc, max_pending=10)
    path.submit("acme", "rows", "r1", {"title": "v1", "status": "open", "amount": 1})
    path.flush()
    assert path.version("acme", "rows", "r1") == 1
    path.submit("acme", "rows", "r1",
                {"title": "v2", "status": "open", "amount": 2}, expected_version=99)
    assert path.flush() == {"applied": 0, "duplicates": 0, "conflicts": 1}
    assert svc.store.get("acme", "rows", "r1").fields["title"] == "v1"
    path.submit("acme", "rows", "r1",
                {"title": "v2", "status": "open", "amount": 2}, expected_version=1)
    assert path.flush()["applied"] == 1
    assert path.version("acme", "rows", "r1") == 2


def test_backpressure_rejects_when_queue_full():
    path = WritePath(_svc(), max_pending=2)
    path.submit("acme", "rows", "r1", {"title": "a", "status": "open", "amount": 1})
    path.submit("acme", "rows", "r2", {"title": "b", "status": "open", "amount": 2})
    with pytest.raises(BackpressureError):
        path.submit("acme", "rows", "r3", {"title": "c", "status": "open", "amount": 3})
    assert path.stats()["rejected"] == 1
    assert path.flush()["applied"] == 2


def test_wal_replay_restores_versions():
    svc = _svc()
    path = WritePath(svc, max_pending=10)
    path.submit("acme", "rows", "r1", {"title": "a", "status": "open", "amount": 1})
    path.submit("acme", "rows", "r1", {"title": "b", "status": "open", "amount": 2},
                expected_version=1)
    path.flush()
    wal = path.wal
    assert len(wal) == 2
    fresh = WritePath(QueryPlatformService(), max_pending=10)
    assert fresh.replay(wal) == 2
    assert fresh.version("acme", "rows", "r1") == 2
