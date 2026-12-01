"""Tests for the batch pipeline (event_intel/batch.py).

Rollups are computed over rows inserted directly into the events table
with explicit received_at values, so each test controls exactly which
hour each event falls in.
"""

from event_intel.batch import (
    backfill,
    compute_hourly_rollups,
    hour_bucket,
    list_rollups,
    write_rollups,
)
from event_intel.store import EventStore


def _seed(store, rows):
    """Insert (source_id, event_type, score, received_at, alert?) rows."""
    for source_id, event_type, score, received_at, alert in rows:
        cur = store.conn.execute(
            "INSERT INTO events (fingerprint, source_id, event_type, text,"
            " score, band, received_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                f"fp-{source_id}-{event_type}-{received_at}",
                source_id,
                event_type,
                "seeded event",
                score,
                "watch" if score >= 40 else "info",
                received_at,
            ),
        )
        if alert:
            store.conn.execute(
                "INSERT INTO alerts (event_id, severity, band, created_at)"
                " VALUES (?, ?, ?, ?)",
                (cur.lastrowid, score, "watch", received_at),
            )
    store.conn.commit()


def test_hour_bucket_floors_to_hour():
    assert hour_bucket(3600 * 5 + 1799) == 3600 * 5
    assert hour_bucket(3600 * 5) == 3600 * 5
    assert hour_bucket(0) == 0


def test_rollups_group_by_source_and_hour():
    store = EventStore()
    h1, h2 = 3600 * 10, 3600 * 11
    _seed(
        store,
        [
            ("wire-1", "outage", 80.0, h1 + 100, True),
            ("wire-1", "outage", 60.0, h1 + 200, True),
            ("wire-1", "outage", 20.0, h1 + 300, False),
            ("wire-2", "cyber", 90.0, h2 + 100, True),
        ],
    )
    rollups = compute_hourly_rollups(store.conn, h1, h2 + 3600)
    assert len(rollups) == 2
    w1 = next(r for r in rollups if r["source_id"] == "wire-1")
    assert w1["hour_start"] == h1
    assert w1["event_count"] == 3
    assert w1["mean_score"] == (80 + 60 + 20) / 3
    assert w1["max_score"] == 80.0
    assert w1["alert_count"] == 2
    assert w1["critical_count"] == 1  # only the 80 scores >= 70
    w2 = next(r for r in rollups if r["source_id"] == "wire-2")
    assert w2["event_count"] == 1 and w2["critical_count"] == 1


def test_rollups_respect_window_bounds():
    store = EventStore()
    h1 = 3600 * 10
    _seed(store, [("wire-1", "outage", 50.0, h1 - 1, False)])
    # Event is one second before the window: no rollup row at all.
    assert compute_hourly_rollups(store.conn, h1, h1 + 3600) == []
    # End is exclusive: an event exactly at the end is excluded.
    _seed(store, [("wire-1", "outage", 50.0, h1 + 3600, False)])
    assert compute_hourly_rollups(store.conn, h1, h1 + 3600) == []


def test_backfill_is_idempotent():
    store = EventStore()
    h1 = 3600 * 10
    _seed(
        store,
        [
            ("wire-1", "outage", 80.0, h1 + 10, True),
            ("wire-1", "outage", 30.0, h1 + 20, False),
        ],
    )
    first = backfill(store.conn, h1, h1 + 3600)
    assert first["rollups_written"] == 1
    assert first["sources"] == ["wire-1"]
    second = backfill(store.conn, h1, h1 + 3600)
    assert second["rollups_written"] == 1
    stored = list_rollups(store.conn, "wire-1")
    assert len(stored) == 1  # re-running did not double count
    assert stored[0]["event_count"] == 2
    assert stored[0]["mean_score"] == 55.0


def test_backfill_empty_window_writes_nothing():
    store = EventStore()
    summary = backfill(store.conn, 3600 * 10, 3600 * 11)
    assert summary["rollups_written"] == 0
    assert summary["sources"] == []
    assert list_rollups(store.conn) == []


def test_backfill_reversed_window_is_noop():
    store = EventStore()
    assert backfill(store.conn, 3600 * 11, 3600 * 10)["rollups_written"] == 0


def test_write_rollups_replaces_on_rerun():
    store = EventStore()
    h1 = 3600 * 10
    rows = [
        {
            "source_id": "wire-1",
            "hour_start": h1,
            "event_count": 2,
            "mean_score": 50.0,
            "max_score": 80.0,
            "alert_count": 1,
            "critical_count": 1,
        }
    ]
    assert write_rollups(store.conn, rows) == 1
    rows[0]["event_count"] = 5
    assert write_rollups(store.conn, rows) == 1
    stored = list_rollups(store.conn)
    assert len(stored) == 1 and stored[0]["event_count"] == 5


def test_list_rollups_filters_by_source():
    store = EventStore()
    h1 = 3600 * 10
    _seed(
        store,
        [
            ("wire-1", "outage", 80.0, h1 + 10, True),
            ("wire-2", "cyber", 90.0, h1 + 20, True),
        ],
    )
    backfill(store.conn, h1, h1 + 3600)
    assert len(list_rollups(store.conn)) == 2
    only_w1 = list_rollups(store.conn, "wire-1")
    assert len(only_w1) == 1 and only_w1[0]["source_id"] == "wire-1"
