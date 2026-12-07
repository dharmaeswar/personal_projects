"""Tests for solver-driven scenario search and validation."""

from funnel_sim.funnel import FunnelParams, generate_reservations, simulate_funnel
from funnel_sim.optimize import search_scenarios
from funnel_sim.validate import validate_against_realized
import pytest


def test_search_returns_valid_settings():
    found = search_scenarios(n_reservations=1000, seed=21, inventory_cap=300,
                             maxiter=4, popsize=5)
    assert 100 <= found["best_weekly_invite_cap"] <= 900
    assert 0.5 <= found["best_invite_rate"] <= 1.0
    assert found["delivered"] > 0
    assert found["within_cap"] is True


def test_search_beats_baseline():
    baseline = simulate_funnel(generate_reservations(1000, seed=21),
                               FunnelParams(seed=21))
    found = search_scenarios(n_reservations=1000, seed=21, inventory_cap=300,
                             maxiter=4, popsize=5)
    assert found["delivered"] >= baseline.delivered


def test_validation_passes_on_matching_series():
    result = validate_against_realized([10, 12, 11], [10, 12, 11])
    assert result["passed"] is True
    assert result["mape"] == 0.0


def test_validation_fails_on_bad_forecast():
    result = validate_against_realized([100, 100, 100], [10, 10, 10])
    assert result["passed"] is False
    assert result["mape"] > 0.15


def test_validation_interval_coverage():
    result = validate_against_realized(
        [10, 12, 11], [10, 12, 11],
        p10_weekly=[9, 11, 10], p90_weekly=[11, 13, 12])
    assert result["interval_coverage"] == 1.0


def test_validation_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        validate_against_realized([1, 2], [1])
    with pytest.raises(ValueError):
        validate_against_realized([], [])


def test_validation_bias_sign():
    over = validate_against_realized([12, 12], [10, 10])
    under = validate_against_realized([8, 8], [10, 10])
    assert over["bias_per_week"] == 2.0
    assert under["bias_per_week"] == -2.0
