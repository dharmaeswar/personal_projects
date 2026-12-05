"""Tests for broker-algo selection: schedules, ranking, crowd benchmark."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from replay.algo_selection import (
    ASSET_PROFILES,
    compare_algos,
    crowd_percentile,
    is_schedule,
    pov_schedule,
    seeded_peer_costs,
)


def _bars():
    # 4 one-minute bars, rising prices, known volumes.
    return [
        {"bar_start_ns": 0, "open": 100.0, "high": 100.5, "low": 99.8,
         "close": 100.2, "volume": 1000, "trades": 10},
        {"bar_start_ns": 60_000_000_000, "open": 100.2, "high": 101.0,
         "low": 100.1, "close": 100.8, "volume": 2000, "trades": 20},
        {"bar_start_ns": 120_000_000_000, "open": 100.8, "high": 101.2,
         "low": 100.7, "close": 101.0, "volume": 1000, "trades": 10},
        {"bar_start_ns": 180_000_000_000, "open": 101.0, "high": 101.5,
         "low": 100.9, "close": 101.3, "volume": 4000, "trades": 40},
    ]


def test_pov_schedule_sums_and_respects_participation():
    slices = pov_schedule(1000, [1000, 2000, 1000, 4000])
    assert sum(slices) == 1000
    # First slice is capped at 20% of its bar's volume.
    assert slices[0] == 200


def test_pov_schedule_rejects_bad_inputs():
    with pytest.raises(ValueError):
        pov_schedule(0, [1000])
    with pytest.raises(ValueError):
        pov_schedule(100, [])
    with pytest.raises(ValueError):
        pov_schedule(100, [1000], participation=0)
    with pytest.raises(ValueError):
        pov_schedule(100, [1000], participation=1.5)


def test_is_schedule_sums_and_is_front_loaded():
    slices = is_schedule(100, 4)
    assert sum(slices) == 100
    assert slices[0] > slices[-1]
    assert slices == sorted(slices, reverse=True)


def test_is_schedule_rejects_bad_inputs():
    with pytest.raises(ValueError):
        is_schedule(0, 4)
    with pytest.raises(ValueError):
        is_schedule(100, 0)
    with pytest.raises(ValueError):
        is_schedule(100, 4, decay=1.0)


def test_compare_algos_ranks_all_four_and_recommends_cheapest():
    out = compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0)
    assert out["ranking"] == sorted(
        out["ranking"], key=lambda a: next(
            r["total_expected_cost_bps"] for r in out["results"]
            if r["algo"] == a))
    cheapest = min(out["results"],
                   key=lambda r: r["total_expected_cost_bps"])
    assert out["recommended_algo"] == cheapest["algo"]
    for r in out["results"]:
        assert r["fill_rate"] > 0
        assert r["total_expected_cost_bps"] is not None


def test_compare_algos_is_deterministic():
    first = compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0)
    second = compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0)
    assert first == second


def test_compare_algos_asset_profiles_change_the_cap():
    assert ASSET_PROFILES["bond"]["participation_cap"] < \
        ASSET_PROFILES["futures"]["participation_cap"]
    bond = compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0,
                         asset_class="bond")
    futures = compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0,
                            asset_class="futures")
    assert bond["asset_class"] == "bond"
    assert futures["asset_class"] == "futures"


def test_compare_algos_rejects_unknown_algo_or_asset():
    with pytest.raises(ValueError):
        compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0,
                      algos=("twap", "nope"))
    with pytest.raises(ValueError):
        compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0,
                      asset_class="crypto")
    with pytest.raises(ValueError):
        compare_algos(_bars(), 1000, "buy", 1_000_000, 120.0, algos=())


def test_seeded_peer_costs_are_deterministic_and_positive():
    first = seeded_peer_costs(50, seed=7)
    second = seeded_peer_costs(50, seed=7)
    assert first == second
    assert all(c > 0 for c in first)
    assert seeded_peer_costs(50, seed=8) != first


def test_crowd_percentile_bounds_and_ordering():
    peers = [10.0, 20.0, 30.0, 40.0]
    assert crowd_percentile(5.0, peers) == 100.0
    assert crowd_percentile(50.0, peers) == 0.0
    assert crowd_percentile(25.0, peers) == 50.0
    with pytest.raises(ValueError):
        crowd_percentile(10.0, [])
