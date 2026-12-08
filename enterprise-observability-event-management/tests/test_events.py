"""Tests for event generation: seeded, deterministic, incidents planted."""
from observability.events import SERVICES, generate_events, generate_metric_series


def test_generation_is_deterministic():
    first = generate_events(seed=42)
    second = generate_events(seed=42)
    assert first == second
    assert len(first) > 0


def test_all_services_present():
    events = generate_events(seed=42)
    seen = {e.service for e in events}
    assert seen == set(SERVICES)


def test_payments_latency_spike_is_planted():
    events = generate_events(seed=42)
    spike = [e for e in events if e.service == "payments-api"
             and e.metric == "latency_ms" and 120 <= e.minute < 150]
    assert spike
    assert max(e.value for e in spike) > 500
    baseline = [e for e in events if e.service == "payments-api"
                and e.metric == "latency_ms" and e.minute < 100]
    assert max(e.value for e in baseline) < 500


def test_duplicate_alert_noise_is_planted():
    events = generate_events(seed=42)
    breach = [e for e in events if e.metric == "latency_breach"]
    assert breach
    # Same fingerprint repeats within a minute: raw noise the pipeline must remove.
    fps = [e.fingerprint for e in breach]
    assert len(fps) > len(set(fps))


def test_metric_series_matches_event_stream_length():
    samples = generate_metric_series(seed=42)
    assert len(samples) == 240 * len(SERVICES)
    failures = [s for s in samples if not s.success]
    assert failures  # planted failures during the payments-api spike
    assert all(s.service == "payments-api" or s.service == "checkout-api"
               for s in failures)
