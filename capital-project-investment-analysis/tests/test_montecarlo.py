"""Tests for the Monte Carlo investment-risk simulation."""

import pytest

from investment_analysis.cashflows import ProjectCashFlows
from investment_analysis.montecarlo import (
    simulate_returns, summarize_simulation, triangular)


def test_triangular_stays_in_range():
    import random
    rng = random.Random(1)
    draws = [triangular(rng, 10.0, 20.0, 30.0) for _ in range(500)]
    assert min(draws) >= 10.0 and max(draws) <= 30.0
    assert 15.0 < sum(draws) / len(draws) < 25.0  # mean near the mode


def test_simulation_is_seeded_and_reproducible():
    p = ProjectCashFlows()
    first = simulate_returns(p, trials=50, seed=7)
    second = simulate_returns(p, trials=50, seed=7)
    assert first == second


def test_simulation_draws_stay_in_driver_ranges():
    p = ProjectCashFlows()
    results = simulate_returns(p, trials=200, seed=3)
    for r in results:
        assert 187.0 <= r["capex_total"] <= 275.0
        assert 19.2 <= r["throughput"] <= 26.4
        assert 9.20 <= r["margin"] <= 13.80


def test_simulation_summary_ordering():
    p = ProjectCashFlows()
    summary = summarize_simulation(simulate_returns(p, trials=500, seed=11))
    assert summary["npv_p10"] < summary["npv_p50"] < summary["npv_p90"]
    assert summary["irr_p10"] < summary["irr_p50"] < summary["irr_p90"]
    assert 0.0 <= summary["p_npv_positive"] <= 1.0
    assert summary["trials"] == 500


def test_simulation_median_near_base_case():
    from investment_analysis.cashflows import npv
    p = ProjectCashFlows()
    base_npv = npv(p.cashflows(), p.discount_rate)
    summary = summarize_simulation(simulate_returns(p, trials=2000, seed=5))
    # Median of a roughly symmetric driver draw lands near the base case.
    assert abs(summary["npv_p50"] - base_npv) < 0.35 * abs(base_npv)


def test_summary_rejects_empty_results():
    with pytest.raises(ValueError):
        summarize_simulation([])
