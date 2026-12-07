"""Tests for the funnel core: determinism, metering, stage ordering."""

import pytest

from funnel_sim.funnel import (
    FunnelParams,
    generate_reservations,
    run_replications,
    simulate_funnel,
)


def test_same_seed_same_result():
    res = generate_reservations(1000, seed=1)
    a = simulate_funnel(res, FunnelParams(seed=5))
    b = simulate_funnel(res, FunnelParams(seed=5))
    assert a.to_dict() == b.to_dict()


def test_different_seed_different_result():
    res = generate_reservations(1000, seed=1)
    a = simulate_funnel(res, FunnelParams(seed=5))
    b = simulate_funnel(res, FunnelParams(seed=6))
    assert a.delivered != b.delivered or a.weekly_delivered != b.weekly_delivered


def test_stage_counts_never_increase():
    res = generate_reservations(2000, seed=3)
    out = simulate_funnel(res, FunnelParams(seed=3))
    assert out.reservations == 2000
    assert out.invited <= out.reservations
    assert out.ordered <= out.invited
    assert out.matched <= out.ordered
    assert out.delivered <= out.matched
    assert out.end_of_quarter_inventory >= 0


def test_weekly_delivered_sums_to_delivered():
    res = generate_reservations(2000, seed=3)
    out = simulate_funnel(res, FunnelParams(seed=3))
    assert sum(out.weekly_delivered) == out.delivered
    assert len(out.weekly_delivered) == 13


def test_zero_invite_cap_delivers_nothing():
    res = generate_reservations(500, seed=2)
    out = simulate_funnel(res, FunnelParams(weekly_invite_cap=0, seed=2))
    assert out.invited == 0
    assert out.delivered == 0


def test_higher_cap_delivers_at_least_as_much():
    res = generate_reservations(3000, seed=4)
    low = simulate_funnel(res, FunnelParams(weekly_invite_cap=100, seed=4))
    high = simulate_funnel(res, FunnelParams(weekly_invite_cap=900, seed=4))
    assert high.delivered >= low.delivered


def test_invalid_params_raise():
    res = generate_reservations(10, seed=1)
    with pytest.raises(ValueError):
        simulate_funnel(res, FunnelParams(weekly_invite_cap=-1))
    with pytest.raises(ValueError):
        simulate_funnel(res, FunnelParams(invite_rate=1.5))
    with pytest.raises(ValueError):
        simulate_funnel(res, FunnelParams(order_rate=-0.1))
    with pytest.raises(ValueError):
        simulate_funnel(res, FunnelParams(match_rate=2.0))


def test_reservations_spread_across_horizon():
    res = generate_reservations(500, horizon_weeks=13, seed=9)
    weeks = {r.week for r in res}
    assert len(weeks) > 5
    assert all(0 <= r.week < 13 for r in res)


def test_replications_percentiles_ordered():
    res = generate_reservations(2000, seed=6)
    dist = run_replications(res, FunnelParams(seed=6), n_reps=20)
    assert dist["delivered_p10"] <= dist["delivered_p50"] <= dist["delivered_p90"]
    assert dist["delivered_min"] <= dist["delivered_mean"] <= dist["delivered_max"]
    assert dist["n_reps"] == 20


def test_replications_reject_zero_reps():
    res = generate_reservations(10, seed=1)
    with pytest.raises(ValueError):
        run_replications(res, FunnelParams(seed=1), n_reps=0)


def test_to_dict_is_json_serializable():
    import json

    res = generate_reservations(500, seed=2)
    out = simulate_funnel(res, FunnelParams(seed=2))
    json.dumps(out.to_dict())
