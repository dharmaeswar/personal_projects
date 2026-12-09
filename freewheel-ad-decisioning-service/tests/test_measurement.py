"""Tests for measurement, privacy processing, partner exchange, monitoring."""
from ad_decisioning.measurement import (
    CampaignMeasurement, ConsentRecord, ConversionEvent, LatencyMonitor,
    MeasurementStore, export_audience_segment, sign_payload, verify_payload)
from ad_decisioning.models import Decision


def _store():
    store = MeasurementStore()
    store.set_consent(ConsentRecord("user-1", "US", True, True))
    store.set_consent(ConsentRecord("user-2", "EU", True, False))
    store.set_consent(ConsentRecord("user-3", "US-CA", False, False))
    return store


def _events():
    return [
        ConversionEvent("e1", "user-1", "camp-a", "impression", 1_700_000_000),
        ConversionEvent("e2", "user-1", "camp-a", "click", 1_700_000_010),
        ConversionEvent("e3", "user-1", "camp-a", "conversion", 1_700_000_020, 49.99),
        ConversionEvent("e4", "user-2", "camp-a", "impression", 1_700_000_030),
        ConversionEvent("e5", "user-3", "camp-a", "conversion", 1_700_000_040, 99.00),
    ]


def test_consented_events_stored():
    store = _store()
    assert store.record_event(_events()[0]) is True
    assert len(store.events) == 1


def test_no_consent_event_excluded_with_reason():
    store = _store()
    assert store.record_event(_events()[4]) is False  # user-3 opted out
    assert len(store.events) == 0
    assert store.excluded[0][1] == "no measurement consent"


def test_unknown_user_excluded_by_default():
    store = _store()
    event = ConversionEvent("e9", "ghost", "camp-a", "click", 1_700_000_000)
    assert store.record_event(event) is False


def test_measurement_aggregates_per_campaign():
    store = _store()
    for event in _events():
        store.record_event(event)
    decisions = [Decision("r1", "li-1", "camp-a", 0.012, "served"),
                 Decision("r2", "li-1", "camp-a", 0.012, "served")]
    result = store.measure(decisions)
    m = result["camp-a"]
    assert m.impressions == 2  # user-1 + user-2 (user-3 excluded)
    assert m.clicks == 1
    assert m.conversions == 1  # user-3's $99 conversion excluded
    assert m.conversion_value == 49.99
    assert m.spend == 0.024
    assert m.ctr == 0.5
    assert m.cost_per_conversion == 0.024


def test_cost_per_conversion_none_without_conversions():
    m = CampaignMeasurement("camp-x", impressions=10, clicks=2)
    assert m.cost_per_conversion is None
    assert m.ctr == 0.2


def test_erasure_removes_user_events():
    store = _store()
    for event in _events():
        store.record_event(event)
    removed = store.erase_user("user-1")
    assert removed == 3
    assert all(e.user_id != "user-1" for e in store.events)
    assert "user-1" not in store.consents


def test_signed_payload_verifies():
    payload = {"campaign_id": "camp-a", "user_ids": ["user-1"]}
    sig = sign_payload(payload, b"secret")
    assert verify_payload(payload, sig, b"secret") is True


def test_tampered_payload_fails_verification():
    payload = {"campaign_id": "camp-a", "user_ids": ["user-1"]}
    sig = sign_payload(payload, b"secret")
    assert verify_payload({"campaign_id": "camp-a", "user_ids": ["user-1", "user-2"]},
                          sig, b"secret") is False


def test_wrong_secret_fails_verification():
    payload = {"campaign_id": "camp-a", "user_ids": ["user-1"]}
    sig = sign_payload(payload, b"secret")
    assert verify_payload(payload, sig, b"other-secret") is False


def test_audience_export_includes_only_sharing_consented():
    store = _store()
    out = export_audience_segment(store, "camp-a",
                                  ["user-1", "user-2", "user-3"], b"secret")
    assert out["payload"]["user_ids"] == ["user-1"]  # user-2 no sharing, user-3 opted out
    assert out["excluded"] == 2
    assert verify_payload(out["payload"], out["signature"], b"secret") is True


def test_latency_percentiles():
    monitor = LatencyMonitor()
    for ms in [5, 8, 10, 12, 15, 20, 25, 30, 40, 100]:
        monitor.observe(ms)
    assert monitor.p50_ms() == 17.5
    assert monitor.p95_ms() == 100
    assert monitor.error_rate == 0.0
    assert monitor.alerts() == ["p95_latency_high:100.0ms"]


def test_error_rate_alert():
    monitor = LatencyMonitor()
    for _ in range(98):
        monitor.observe(10.0)
    for _ in range(2):
        monitor.observe(10.0, error=True)
    assert monitor.error_rate == 0.02
    assert monitor.alerts() == ["error_rate_high:0.020"]


def test_empty_monitor_has_no_alerts():
    monitor = LatencyMonitor()
    assert monitor.p50_ms() is None
    assert monitor.p95_ms() is None
    assert monitor.alerts() == []


def test_consent_can_be_updated():
    store = _store()
    store.set_consent(ConsentRecord("user-3", "US-CA", True, True))
    assert store.record_event(_events()[4]) is True
