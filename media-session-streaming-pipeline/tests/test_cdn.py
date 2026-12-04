from datetime import datetime, timezone

import pandas as pd
import pytest

from session_stream.cdn import (
    CACHE_STATUSES, POPS, cache_hit_ratio, check_delivery,
    cleanse_deliveries, delivery_quality_report, generate_delivery_events,
    quarantine_summary, rebuffer_by_pop, to_frame,
)


def _rec(**over):
    rec = {
        "delivery_id": "d1", "session_id": "s1", "title_id": "title-001",
        "pop": "iad", "cache_status": "HIT", "bytes_delivered": 4500000,
        "rebuffer_seconds": 0.0, "bitrate_kbps": 4500,
        "event_ts": datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc),
    }
    rec.update(over)
    return rec


def test_clean_record_has_no_issues():
    assert check_delivery(_rec()) == []


def test_missing_field_flagged():
    rec = _rec()
    del rec["pop"]
    assert check_delivery(rec) == ["missing:pop"]


def test_unknown_pop_flagged():
    issues = check_delivery(_rec(pop="xx9"))
    assert any(i.startswith("bad_pop") for i in issues)


def test_bad_cache_status_flagged():
    issues = check_delivery(_rec(cache_status="WARM"))
    assert any(i.startswith("bad_cache_status") for i in issues)


def test_negative_bytes_flagged():
    assert "negative_bytes" in check_delivery(_rec(bytes_delivered=-100))


def test_negative_rebuffer_flagged():
    assert "negative_rebuffer" in check_delivery(_rec(rebuffer_seconds=-1.0))


def test_generation_is_deterministic():
    first = generate_delivery_events(50, seed=42)
    second = generate_delivery_events(50, seed=42)
    assert first == second
    assert len(first) == 50
    assert {r["pop"] for r in first} <= set(POPS) | {"xx9"}
    assert {r["cache_status"] for r in first} <= set(CACHE_STATUSES)


def test_generation_quarantines_dirty_rows():
    events = generate_delivery_events(200, seed=42)
    good, quar = cleanse_deliveries(events)
    assert len(good) + len(quar) == 200
    assert quar, "seeded dirty rows should be quarantined"
    assert all("quarantine_reason" in r for r in quar)
    assert quarantine_summary(quar)


def test_duplicate_delivery_id_quarantined():
    good, quar = cleanse_deliveries([_rec(), _rec()])
    assert len(good) == 1 and len(quar) == 1
    assert quar[0]["quarantine_reason"] == "duplicate_delivery_id"


def test_cache_hit_ratio_math():
    df = to_frame([_rec(delivery_id=f"d{i}", cache_status=s)
                   for i, s in enumerate(["HIT", "HIT", "MISS", "STALE"])])
    hits = cache_hit_ratio(df)
    assert hits["overall"] == 0.5
    assert hits["by_pop"] == {"iad": 0.5}


def test_rebuffer_by_pop_worst_first():
    rows = [_rec(delivery_id="a", pop="iad", rebuffer_seconds=5.0),
            _rec(delivery_id="b", pop="iad", rebuffer_seconds=1.0),
            _rec(delivery_id="c", pop="lax", rebuffer_seconds=0.5)]
    out = rebuffer_by_pop(to_frame(rows))
    assert list(out["pop"]) == ["iad", "lax"]
    assert out.iloc[0]["total_rebuffer_seconds"] == 6.0
    assert out.iloc[0]["fetches"] == 2


def test_delivery_quality_report_totals():
    rows = [_rec(delivery_id="a", bytes_delivered=1000, rebuffer_seconds=2.0),
            _rec(delivery_id="b", bytes_delivered=3000, rebuffer_seconds=0.0,
                 cache_status="MISS")]
    rep = delivery_quality_report(to_frame(rows))
    assert rep["fetches"] == 2
    assert rep["total_bytes"] == 4000
    assert rep["cache_hit_ratio"] == 0.5
    assert rep["total_rebuffer_seconds"] == 2.0
    assert rep["worst_pop"] == "iad"


def test_empty_frame_reports_none():
    df = to_frame([])
    assert cache_hit_ratio(df) == {"overall": None, "by_pop": {}}
    rep = delivery_quality_report(df)
    assert rep["fetches"] == 0 and rep["worst_pop"] is None
