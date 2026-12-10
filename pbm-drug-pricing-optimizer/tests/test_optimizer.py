"""Tests for the LP pricing optimizer."""

import numpy as np
import pytest

from pbm_pricing.data import (
    MIN_TIER_DISCOUNT,
    baseline_prices,
    build_drug_table,
    total_plan_cost_cents,
)
from pbm_pricing.optimizer import floor_implied_avg_cost, optimize_prices


def _setup(guarantee_frac=0.95):
    drugs = build_drug_table()
    baseline = baseline_prices(drugs)
    baseline_cost = total_plan_cost_cents(drugs, baseline.to_numpy())
    baseline_avg = baseline_cost / float(drugs["claims"].sum())
    return drugs, baseline_cost, guarantee_frac * baseline_avg


def test_optimizer_beats_baseline_and_meets_guarantee():
    drugs, baseline_cost, guarantee = _setup()
    result = optimize_prices(drugs, baseline_cost, guarantee)
    assert result.success
    assert result.guarantee_met
    assert result.savings_cents > 0
    assert result.savings_pct > 0
    assert result.total_cost_cents < baseline_cost


def test_prices_respect_floors_and_tier_caps():
    drugs, baseline_cost, guarantee = _setup()
    result = optimize_prices(drugs, baseline_cost, guarantee)
    for idx, (_, row) in enumerate(drugs.iterrows()):
        price = result.prices_cents[idx]
        cap = row["awp_cents"] * (1 - MIN_TIER_DISCOUNT[int(row["tier"])])
        assert price >= row["floor_cents"] - 1e-6
        assert price <= cap + 1e-6


def test_specialty_drugs_priced_at_cap_generics_at_floor():
    # The access-weighted objective prices high-access specialty drugs at
    # their tier cap and low-access generics at their pharmacy floor.
    drugs, baseline_cost, guarantee = _setup()
    result = optimize_prices(drugs, baseline_cost, guarantee)
    by_key = dict(zip(drugs["drug_key"], result.prices_cents))
    for key in ("humira", "stelara", "dupixent"):
        row = drugs[drugs["drug_key"] == key].iloc[0]
        cap = row["awp_cents"] * (1 - MIN_TIER_DISCOUNT[int(row["tier"])])
        assert by_key[key] == pytest.approx(cap, abs=1e-4)
    for key in ("atorvastatin", "metformin", "amoxicillin"):
        row = drugs[drugs["drug_key"] == key].iloc[0]
        assert by_key[key] == pytest.approx(row["floor_cents"], abs=1e-4)


def test_infeasible_guarantee_raises_clear_error():
    drugs, baseline_cost, _ = _setup()
    floor_avg = floor_implied_avg_cost(drugs)
    with pytest.raises(ValueError, match="Infeasible guarantee"):
        optimize_prices(drugs, baseline_cost, floor_avg * 0.5)


def test_loose_guarantee_still_saves():
    drugs, baseline_cost, _ = _setup(guarantee_frac=1.5)
    result = optimize_prices(drugs, baseline_cost, 1.5 * baseline_cost / 27720)
    assert result.guarantee_met
    assert result.savings_cents > 0


def test_higher_lambda_raises_specialty_prices_not_generics():
    drugs, baseline_cost, guarantee = _setup()
    low = optimize_prices(drugs, baseline_cost, guarantee, lam=0.0)
    high = optimize_prices(drugs, baseline_cost, guarantee, lam=1.2)
    by_key_low = dict(zip(drugs["drug_key"], low.prices_cents))
    by_key_high = dict(zip(drugs["drug_key"], high.prices_cents))
    # With lam=0 every drug goes to its floor; with lam=1.2 specialty
    # drugs rise to their caps while generics stay at the floor.
    assert by_key_high["humira"] > by_key_low["humira"]
    assert by_key_high["atorvastatin"] == pytest.approx(by_key_low["atorvastatin"])


def test_binding_constraints_reported():
    drugs, baseline_cost, guarantee = _setup()
    result = optimize_prices(drugs, baseline_cost, guarantee)
    assert result.binding  # floors/caps bind in this formulation
    assert any(b.startswith("floor:") for b in result.binding)
    assert any(b.startswith("tier_cap:") for b in result.binding)


def test_deterministic_rerun():
    drugs, baseline_cost, guarantee = _setup()
    a = optimize_prices(drugs, baseline_cost, guarantee)
    b = optimize_prices(drugs, baseline_cost, guarantee)
    np.testing.assert_allclose(a.prices_cents, b.prices_cents)
