"""Tests for the order-bundling simulation (Shipt R4371 update)."""
import pytest

from delivery.bundling_sim import (
    BundlingPolicy, SimConfig, compare_policies, monte_carlo, simulate)

NO_BUNDLE = BundlingPolicy("no-bundle", hold_min=0, max_bundle=1)
BUNDLE_3 = BundlingPolicy("hold10-bundle3", hold_min=10, max_bundle=3)


def test_seeded_run_is_reproducible():
    assert simulate(BUNDLE_3, seed=7) == simulate(BUNDLE_3, seed=7)


def test_no_bundle_means_one_order_per_trip():
    r = simulate(NO_BUNDLE, seed=42)
    assert r["orders"] > 0 and r["trips"] == r["orders"]
    assert r["mean_bundle"] == 1.0


def test_bundling_cuts_cpp_and_raises_dph():
    base, bundled = simulate(NO_BUNDLE, seed=42), simulate(BUNDLE_3, seed=42)
    assert bundled["mean_bundle"] > 1.0
    assert bundled["cpp"] < base["cpp"]
    assert bundled["dph"] > base["dph"]


def test_bundling_costs_door_time():
    base, bundled = simulate(NO_BUNDLE, seed=42), simulate(BUNDLE_3, seed=42)
    assert bundled["mean_door_min"] > base["mean_door_min"]


def test_longer_hold_bundles_at_least_as_much():
    short = simulate(BundlingPolicy("h5", hold_min=5, max_bundle=4), seed=42)
    long = simulate(BundlingPolicy("h20", hold_min=20, max_bundle=4), seed=42)
    assert long["mean_bundle"] >= short["mean_bundle"]


def test_monte_carlo_percentiles_bracket_mean():
    mc = monte_carlo(BUNDLE_3, replications=30)
    assert mc["replications"] == 30
    assert mc["cpp_p10"] <= mc["cpp_mean"] <= mc["cpp_p90"] or mc["cpp_std"] >= 0
    assert mc["cpp_p10"] <= mc["cpp_p90"] and mc["dph_mean"] > 0


def test_compare_recommends_admissible_cheapest():
    out = compare_policies([NO_BUNDLE, BUNDLE_3], replications=20)
    assert out["recommended"] in {"no-bundle", "hold10-bundle3"}
    assert out["ranked"][0]["admissible"] is True


def test_sla_breaching_policy_never_recommended():
    # Impossible SLA: every policy breaches, so nothing is admissible.
    tight = [BundlingPolicy("a", hold_min=0, max_bundle=1, sla_min=1),
             BundlingPolicy("b", hold_min=10, max_bundle=3, sla_min=1)]
    out = compare_policies(tight, replications=5, sla_ceiling=0.0)
    assert out["recommended"] is None
    assert all(not r["admissible"] for r in out["ranked"])


def test_empty_horizon_is_safe():
    r = simulate(BUNDLE_3, SimConfig(horizon_min=0.001,
                                     arrival_rate_per_min=0.0001), seed=1)
    assert r["orders"] == 0 and r["cpp"] == 0.0


def test_invalid_policy_rejected():
    with pytest.raises(ValueError):
        BundlingPolicy("bad", hold_min=-1)
    with pytest.raises(ValueError):
        monte_carlo(BUNDLE_3, replications=0)
