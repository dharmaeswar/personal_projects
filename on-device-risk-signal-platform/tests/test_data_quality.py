"""Tests for the risk-signal data-quality checks."""

from risk_platform import (
    check_completeness,
    check_drift,
    check_duplicates,
    check_ranges,
    generate_events,
    quality_gate,
    run_all_checks,
)


def _clean_events():
    return generate_events(500, seed=11)


def test_clean_batch_passes_all_checks():
    baseline = generate_events(500, seed=10)
    results = run_all_checks(_clean_events(), baseline)
    assert quality_gate(results)
    assert all(r["passed"] for r in results)


def test_completeness_catches_missing_field():
    events = _clean_events()
    del events[0]["amount"]
    result = check_completeness(events)
    assert not result["passed"]
    assert result["events_with_missing_fields"] == 1


def test_ranges_catch_bad_score_and_amount():
    events = _clean_events()
    events[0]["risk_score"] = 1.4
    events[1]["amount"] = -5.0
    result = check_ranges(events)
    assert not result["passed"]
    assert result["violation_count"] == 2


def test_ranges_catch_unknown_device_model():
    events = _clean_events()
    events[0]["device_model"] = "phone-z"
    result = check_ranges(events)
    assert not result["passed"]


def test_duplicates_catch_repeated_event_id():
    events = _clean_events()
    events[1]["event_id"] = events[0]["event_id"]
    result = check_duplicates(events)
    assert not result["passed"]
    assert result["duplicate_event_ids"] == 1


def test_drift_passes_for_same_distribution():
    baseline = generate_events(2000, seed=12)
    current = generate_events(2000, seed=13)
    result = check_drift(baseline, current)
    assert result["passed"]
    assert result["worst_psi"] < 0.2


def test_drift_fails_when_amounts_shift():
    baseline = generate_events(2000, seed=14)
    current = generate_events(2000, seed=15)
    for event in current:
        event["amount"] *= 8.0
        event["risk_score"] = min(1.0, event["risk_score"] + 0.4)
    result = check_drift(baseline, current)
    assert not result["passed"]
    assert result["worst_psi"] >= 0.2


def test_gate_fails_when_any_check_fails():
    results = run_all_checks(_clean_events())
    assert quality_gate(results)
    bad = _clean_events()
    bad[0]["risk_score"] = 2.0
    assert not quality_gate(run_all_checks(bad))
