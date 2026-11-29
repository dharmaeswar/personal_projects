"""Tests for the synthetic on-device risk-signal generator."""

from risk_platform import generate_events, score_distribution


def test_generate_returns_requested_count():
    events = generate_events(500, seed=1)
    assert len(events) == 500


def test_generation_is_deterministic_for_same_seed():
    assert generate_events(200, seed=3) == generate_events(200, seed=3)


def test_different_seeds_differ():
    assert generate_events(200, seed=3) != generate_events(200, seed=4)


def test_events_carry_all_required_fields():
    required = {
        "event_id", "device_model", "os_version", "channel",
        "merchant_category", "amount", "new_device", "night_transaction",
        "cross_border", "txn_velocity_1h", "risk_score", "is_fraud",
    }
    for event in generate_events(100, seed=5):
        assert required <= set(event)


def test_event_ids_are_unique():
    events = generate_events(1000, seed=6)
    assert len({e["event_id"] for e in events}) == 1000


def test_risk_scores_stay_in_unit_interval():
    for event in generate_events(1000, seed=7):
        assert 0.0 <= event["risk_score"] <= 1.0


def test_fraud_is_rare_but_present():
    events = generate_events(5000, seed=8)
    fraud_rate = sum(e["is_fraud"] for e in events) / len(events)
    assert 0.01 < fraud_rate < 0.10


def test_fraud_events_score_higher_on_average():
    dist = score_distribution(generate_events(5000, seed=9))
    assert dist["fraud"]["mean_score"] > dist["legit"]["mean_score"]
