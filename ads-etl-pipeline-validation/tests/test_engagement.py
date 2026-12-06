"""Tests for the content-engagement batch pipeline (ODS -> DWD -> DWS)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from ads_etl.engagement import (
    EngagementEvent,
    FreshnessMonitor,
    backfill,
    daily_engagement,
    seed_engagement_events,
    to_dwd,
    to_ods,
    user_features,
    validate_event,
)


def _event(**kw):
    base = {
        "event_id": "e1", "user_id": "u1", "content_id": "a1",
        "event_type": "click", "event_ts": "2026-11-03T10:00:00",
        "dwell_seconds": 5,
    }
    base.update(kw)
    return EngagementEvent(**base)


def test_seed_counts():
    clean, bad = seed_engagement_events()
    assert len(clean) == 122  # 120 + 2 late-arriving
    assert len(bad) == 8  # 2 per planted violation type


def test_validate_accepts_clean_event():
    assert validate_event(_event()) is None


def test_validate_flags_each_violation():
    assert validate_event(_event(event_type="hover")) == "unknown event_type"
    assert validate_event(_event(dwell_seconds=-1)) == "negative dwell"
    assert validate_event(_event(user_id="")) == "null user_id"
    assert validate_event(_event(event_type="read", dwell_seconds=0)) == "read with zero dwell"


def test_dwd_quarantines_bad_rows_and_dedupes():
    clean, bad = seed_engagement_events()
    dwd, quarantined = to_dwd(to_ods(clean + bad))
    assert len(dwd) == 122
    assert len(quarantined) == 8
    reasons = sorted({q.reason for q in quarantined})
    assert reasons == ["duplicate event_id", "negative dwell", "null user_id", "unknown event_type"]


def test_late_arriving_flagged_not_quarantined():
    clean, _ = seed_engagement_events()
    dwd, _ = to_dwd(to_ods(clean))
    late = [r for r in dwd if r["late_arriving"] == 1]
    assert len(late) == 2
    assert all(r["event_ts"] < "2026-11-01T00:00:00" for r in late)


def test_daily_engagement_counts_and_ctr():
    rows = [
        {"event_date": "2026-11-03", "content_id": "a1", "event_type": "impression", "dwell_seconds": 0},
        {"event_date": "2026-11-03", "content_id": "a1", "event_type": "impression", "dwell_seconds": 0},
        {"event_date": "2026-11-03", "content_id": "a1", "event_type": "click", "dwell_seconds": 5},
        {"event_date": "2026-11-03", "content_id": "a1", "event_type": "read", "dwell_seconds": 120},
        {"event_date": "2026-11-03", "content_id": "a1", "event_type": "share", "dwell_seconds": 2},
    ]
    agg = daily_engagement(rows)
    assert len(agg) == 1
    row = agg[0]
    assert (row["impressions"], row["clicks"], row["reads"], row["shares"]) == (2, 1, 1, 1)
    assert row["ctr"] == 0.5
    assert row["avg_read_dwell_s"] == 120.0


def test_daily_engagement_zero_impressions_ctr_zero():
    rows = [{"event_date": "2026-11-03", "content_id": "a1", "event_type": "click", "dwell_seconds": 5}]
    assert daily_engagement(rows)[0]["ctr"] == 0.0


def test_user_features_aggregate():
    rows = [
        {"event_date": "2026-11-03", "content_id": "a1", "user_id": "u1", "event_type": "click", "dwell_seconds": 5},
        {"event_date": "2026-11-03", "content_id": "a2", "user_id": "u1", "event_type": "read", "dwell_seconds": 60},
        {"event_date": "2026-11-04", "content_id": "a1", "user_id": "u1", "event_type": "share", "dwell_seconds": 2},
        {"event_date": "2026-11-03", "content_id": "a1", "user_id": "u2", "event_type": "click", "dwell_seconds": 3},
    ]
    feats = {f["user_id"]: f for f in user_features(rows)}
    assert feats["u1"]["total_events"] == 3
    assert feats["u1"]["distinct_content"] == 2
    assert feats["u1"]["total_dwell_s"] == 67
    assert feats["u1"]["active_days"] == 2
    assert feats["u2"]["total_events"] == 1


def test_backfill_is_idempotent():
    clean, bad = seed_engagement_events()
    events = clean + bad
    first = backfill(events, "2026-11-03", "2026-11-05")
    second = backfill(events, "2026-11-03", "2026-11-05")
    assert first == second
    assert len(first) > 0
    assert all("2026-11-03" <= r["event_date"] <= "2026-11-05" for r in first)


def test_backfill_matches_dws_on_full_range():
    clean, bad = seed_engagement_events()
    events = clean + bad
    dwd, _ = to_dwd(to_ods(events))
    assert backfill(events, "2026-10-01", "2026-11-30") == daily_engagement(dwd)


def test_freshness_never_ran():
    monitor = FreshnessMonitor()
    result = monitor.check("DWS")
    assert result["status"] == "never_ran"
    assert result["alert"] is not None


def test_freshness_ok_then_stale():
    monitor = FreshnessMonitor()
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    monitor.mark_complete("DWS", now - timedelta(minutes=30))
    assert monitor.check("DWS", now)["status"] == "ok"
    monitor.mark_complete("ODS", now - timedelta(minutes=90))
    stale = monitor.check("ODS", now)
    assert stale["status"] == "stale"
    assert stale["alert"] is not None and "SLA is 60 min" in stale["alert"]
