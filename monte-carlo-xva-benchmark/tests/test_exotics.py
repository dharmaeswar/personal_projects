import numpy as np
import pytest

from xva_benchmark.exotics import (
    Market, asian_price, autocallable_price, barrier_price, bump_greeks,
    frtb_sa_aggregate, simulate_paths, vanilla_benchmarks,
)

M = Market()


def test_paths_shape_and_seed_reproducible():
    a = simulate_paths(M, 10, 1000, seed=7)
    b = simulate_paths(M, 10, 1000, seed=7)
    assert a.shape == (1000, 11)
    assert np.allclose(a, b)
    assert np.allclose(a[:, 0], M.spot)


def test_paths_reject_bad_inputs():
    with pytest.raises(ValueError):
        simulate_paths(M, 0, 100)
    with pytest.raises(ValueError):
        simulate_paths(M, 10, 1)


def test_asian_single_fixing_matches_vanilla_call():
    price, se = asian_price(M, 100.0, fixings=1, n_paths=60000)
    bench = vanilla_benchmarks(M, 100.0)["call"]
    assert abs(price - bench) < 4 * se + 0.02


def test_asian_averaging_cheaper_than_vanilla():
    asian, _ = asian_price(M, 100.0, fixings=12, n_paths=60000)
    assert asian < vanilla_benchmarks(M, 100.0)["call"]


def test_barrier_unreachable_matches_vanilla():
    price, se = barrier_price(M, 100.0, barrier=1e6, n_paths=60000)
    bench = vanilla_benchmarks(M, 100.0)["call"]
    assert abs(price - bench) < 4 * se + 0.02


def test_barrier_knockout_cheaper_and_monotone():
    near, _ = barrier_price(M, 100.0, barrier=120.0, n_paths=60000)
    far, _ = barrier_price(M, 100.0, barrier=150.0, n_paths=60000)
    assert 0 < near < far < vanilla_benchmarks(M, 100.0)["call"]


def test_down_and_out_put_below_vanilla_put():
    price, _ = barrier_price(M, 100.0, barrier=70.0, kind="put",
                             direction="down-and-out", n_paths=60000)
    assert 0 < price < vanilla_benchmarks(M, 100.0)["put"]


def test_barrier_bad_direction():
    with pytest.raises(ValueError):
        barrier_price(M, 100.0, barrier=120.0, direction="sideways")


def test_autocallable_price_in_sane_range():
    price, se = autocallable_price(M, n_paths=60000)
    assert 0.7 < price < 1.10
    assert se > 0


def test_autocallable_higher_coupon_worth_more():
    low, _ = autocallable_price(M, coupon=0.02, n_paths=60000)
    high, _ = autocallable_price(M, coupon=0.12, n_paths=60000)
    assert high > low


def test_greeks_signs_for_asian_call():
    greeks = bump_greeks(lambda m: asian_price(m, 100.0, fixings=12,
                                               n_paths=40000), M)
    assert 0 < greeks["delta"] < 1
    assert greeks["vega"] > 0


def test_frtb_aggregation_diversification_and_hedge():
    single = frtb_sa_aggregate([[10.0]])
    assert single == pytest.approx(10.0)
    diversified = frtb_sa_aggregate([[10.0], [10.0]])
    assert 10.0 < diversified < 20.0
    hedged = frtb_sa_aggregate([[10.0, -10.0]])
    assert hedged == pytest.approx(10.0)
    assert hedged < frtb_sa_aggregate([[10.0, 10.0]])
    assert frtb_sa_aggregate([]) == 0.0
    assert frtb_sa_aggregate([[], []]) == 0.0
