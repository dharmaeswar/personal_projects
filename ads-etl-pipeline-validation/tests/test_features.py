"""Tests for ads_etl.features: point-in-time features, the online store,
the training/serving skew gate, and serving-latency measurement."""

from ads_etl.data import generate_ads, generate_campaigns, generate_events
from ads_etl.features import (
    OnlineFeatureStore,
    check_training_serving_skew,
    compute_all_features,
    compute_features,
    measure_serving_latency,
)


def _events():
    campaigns = generate_campaigns()
    ads = generate_ads(campaigns)
    clean, _bad, _all = generate_events(campaigns, ads)
    return clean


def test_point_in_time_excludes_future_events():
    events = _events()
    ad_id = events[0]["ad_id"]
    early = compute_features(events, ad_id, "2026-09-15T00:00:00")
    late = compute_features(events, ad_id, "2026-11-16T23:59:59")
    assert early["event_count"] < late["event_count"]
    assert early["impressions"] <= late["impressions"]
    assert early["spend_usd"] <= late["spend_usd"]


def test_ctr_is_clicks_over_impressions():
    events = _events()
    ad_id = events[0]["ad_id"]
    feats = compute_features(events, ad_id, "2026-11-16T23:59:59")
    assert feats["impressions"] > 0
    assert feats["ctr"] == round(
        feats["clicks"] / feats["impressions"], 6
    )


def test_cold_start_ad_gets_zero_vector():
    events = _events()
    feats = compute_features(events, "AD-DOES-NOT-EXIST", "2026-11-16T23:59:59")
    assert feats["event_count"] == 0
    assert feats["ctr"] == 0.0
    assert feats["hours_since_last_event"] is None


def test_spend_7d_never_exceeds_total_spend():
    events = _events()
    all_feats = compute_all_features(events, "2026-11-16T23:59:59")
    assert len(all_feats) == 30
    for feats in all_feats.values():
        assert feats["spend_7d_usd"] <= feats["spend_usd"]
        assert feats["hours_since_last_event"] is not None


def test_store_serves_fresh_entry():
    store = OnlineFeatureStore(max_age_seconds=3600)
    feats = {"impressions": 10}
    store.put("AD0001", feats, "2026-11-16T10:00:00")
    got, fresh = store.get("AD0001", "2026-11-16T10:30:00")
    assert got == feats and fresh is True


def test_store_flags_stale_entry_but_still_returns_it():
    store = OnlineFeatureStore(max_age_seconds=3600)
    store.put("AD0001", {"impressions": 10}, "2026-11-16T10:00:00")
    got, fresh = store.get("AD0001", "2026-11-16T11:00:01")
    assert got == {"impressions": 10} and fresh is False


def test_store_miss_returns_none_not_fresh():
    store = OnlineFeatureStore()
    got, fresh = store.get("AD-MISSING", "2026-11-16T10:00:00")
    assert got is None and fresh is False


def test_evict_stale_removes_only_old_entries():
    store = OnlineFeatureStore(max_age_seconds=3600)
    store.put("AD-OLD", {"impressions": 1}, "2026-11-16T09:00:00")
    store.put("AD-NEW", {"impressions": 2}, "2026-11-16T10:30:00")
    evicted = store.evict_stale("2026-11-16T11:00:00")
    assert evicted == ["AD-OLD"]
    assert store.get("AD-NEW", "2026-11-16T11:00:00")[1] is True


def test_skew_gate_passes_on_identical_vectors():
    events = _events()
    feats = compute_features(events, events[0]["ad_id"], "2026-11-16T23:59:59")
    result = check_training_serving_skew(feats, dict(feats))
    assert result["pass"] is True
    assert result["mismatches"] == []


def test_skew_gate_catches_drift_beyond_tolerance():
    offline = {
        "impressions": 1000,
        "clicks": 50,
        "spend_usd": 75.0,
        "ctr": 0.05,
        "spend_7d_usd": 40.0,
    }
    online = dict(offline, clicks=60, spend_usd=90.0, ctr=0.06)
    result = check_training_serving_skew(offline, online)
    assert result["pass"] is False
    flagged = {m["feature"] for m in result["mismatches"]}
    assert flagged == {"clicks", "spend_usd", "ctr"}


def test_skew_gate_tolerates_tiny_differences():
    offline = {
        "impressions": 1000,
        "clicks": 50,
        "spend_usd": 75.0,
        "ctr": 0.05,
        "spend_7d_usd": 40.0,
    }
    online = dict(offline, spend_usd=75.5)  # 0.7% drift, under 1% tol
    result = check_training_serving_skew(offline, online)
    assert result["pass"] is True


def test_latency_percentiles_are_ordered_and_non_negative():
    store = OnlineFeatureStore()
    events = _events()
    all_feats = compute_all_features(events, "2026-11-16T23:59:59")
    for ad_id, feats in all_feats.items():
        store.put(ad_id, feats, "2026-11-16T23:59:59")
    result = measure_serving_latency(
        store, sorted(all_feats), "2026-11-16T23:59:59", rounds=10
    )
    assert result["n"] == 300
    assert 0 <= result["p50_ms"] <= result["p95_ms"] <= result["p99_ms"]
    assert result["max_ms"] >= result["p99_ms"]
