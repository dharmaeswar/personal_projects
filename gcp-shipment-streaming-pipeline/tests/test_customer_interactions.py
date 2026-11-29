"""Tests for the omni-channel customer interaction module."""

from datetime import datetime, timezone

from shipment_stream.customer_interactions import (
    CHANNELS,
    DimensionalModel,
    dedupe_interactions,
    generate_interactions,
    parse_interaction,
    validate_interaction,
)


def _raw(**overrides):
    base = {
        "interaction_id": "int-00001",
        "customer_id": "CUST-1001",
        "channel": "web",
        "interaction_type": "trade",
        "event_ts": "2026-11-25T10:00:00+00:00",
        "session_id": "sess-101",
        "product": "brokerage",
    }
    base.update(overrides)
    return base


def test_valid_event_passes():
    assert validate_interaction(_raw()) == []


def test_missing_required_field():
    errors = validate_interaction(_raw(customer_id=""))
    assert any("customer_id" in e for e in errors)


def test_unknown_channel_rejected():
    errors = validate_interaction(_raw(channel="carrier-pigeon"))
    assert any("unknown channel" in e for e in errors)


def test_unknown_interaction_type_rejected():
    errors = validate_interaction(_raw(interaction_type="teleport"))
    assert any("unknown interaction_type" in e for e in errors)


def test_unknown_product_rejected():
    errors = validate_interaction(_raw(product="crypto-vault"))
    assert any("unknown product" in e for e in errors)


def test_bad_timestamp_rejected():
    errors = validate_interaction(_raw(event_ts="not-a-date"))
    assert any("unparseable event_ts" in e for e in errors)


def test_non_object_rejected():
    assert validate_interaction("nope") == ["event is not an object"]


def test_parse_carries_extras():
    ev = parse_interaction(_raw(new_field="kept"))
    assert ev.extras == {"new_field": "kept"}


def test_parse_rejects_bad_event():
    try:
        parse_interaction(_raw(channel="smoke-signal"))
    except ValueError as exc:
        assert "unknown channel" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_generate_is_deterministic():
    assert generate_interactions(50) == generate_interactions(50)


def test_generate_includes_one_duplicate():
    events = generate_interactions(120)
    assert len(events) == 121
    assert events[-1] == events[5]


def test_dedupe_drops_redelivery():
    parsed = [parse_interaction(r) for r in generate_interactions(120)]
    unique, dups = dedupe_interactions(parsed)
    assert len(unique) == 120
    assert len(dups) == 1


def test_dimensional_model_loads_and_partitions():
    parsed = [parse_interaction(r) for r in generate_interactions(120)]
    unique, _ = dedupe_interactions(parsed)
    model = DimensionalModel()
    assert model.load(unique) == 120
    assert model.fact_rows() == 120
    assert list(model.fact_partitions) == ["2026-11-25"]


def test_dim_customer_tracks_channels_and_counts():
    parsed = [parse_interaction(r) for r in generate_interactions(120)]
    unique, _ = dedupe_interactions(parsed)
    model = DimensionalModel()
    model.load(unique)
    assert 0 < len(model.dim_customer) <= 50
    total = sum(model.interactions_per_customer().values())
    assert total == 120
    for dim in model.dim_customer.values():
        assert dim["channels"]
        assert dim["first_seen"] <= dim["last_seen"]


def test_channel_mix_covers_all_channels_and_sums():
    parsed = [parse_interaction(r) for r in generate_interactions(120)]
    unique, _ = dedupe_interactions(parsed)
    model = DimensionalModel()
    model.load(unique)
    mix = model.channel_mix()
    assert set(mix) == set(CHANNELS)
    assert sum(mix.values()) == 120


def test_dim_channel_counts_match_fact():
    parsed = [parse_interaction(r) for r in generate_interactions(120)]
    unique, _ = dedupe_interactions(parsed)
    model = DimensionalModel()
    model.load(unique)
    for ch in CHANNELS:
        counted = sum(
            1
            for rows in model.fact_partitions.values()
            for r in rows
            if r["channel"] == ch
        )
        assert model.dim_channel[ch]["interaction_count"] == counted
