"""Tests for financing optimization."""
import pytest

from financing.optimization import BorrowNeed, Counterparty, FinancingOptimizer, optimize_financing


def _counterparties():
    return [
        Counterparty(name="Cheap", fee_bps=100.0, max_supply=1_000_000),
        Counterparty(name="Mid", fee_bps=200.0, max_supply=1_000_000),
        Counterparty(name="Expensive", fee_bps=400.0, max_supply=1_000_000),
    ]


def test_cheapest_filled_first():
    result = optimize_financing([BorrowNeed("AAA", 500_000)], _counterparties())
    assert len(result["allocations"]) == 1
    assert result["allocations"][0].counterparty == "Cheap"
    assert result["total_cost"] == pytest.approx(500_000 * 0.01)
    assert result["unfilled"] == {}


def test_spills_to_next_cheapest_when_supply_runs_out():
    result = optimize_financing([BorrowNeed("AAA", 1_500_000)], _counterparties())
    by_cp = {a.counterparty: a.amount for a in result["allocations"]}
    assert by_cp == {"Cheap": 1_000_000, "Mid": 500_000}
    assert result["total_cost"] == pytest.approx(1_000_000 * 0.01 + 500_000 * 0.02)


def test_unfilled_when_total_supply_short():
    result = optimize_financing([BorrowNeed("AAA", 5_000_000)], _counterparties())
    assert result["unfilled"] == {"AAA": 2_000_000}
    assert result["total_cost"] == pytest.approx(
        1_000_000 * 0.01 + 1_000_000 * 0.02 + 1_000_000 * 0.04)


def test_entity_cap_respected():
    cps = [
        Counterparty(name="A", fee_bps=100.0, max_supply=2_000_000,
                     entity="E1", entity_cap=800_000),
        Counterparty(name="B", fee_bps=200.0, max_supply=2_000_000,
                     entity="E1", entity_cap=800_000),
    ]
    result = optimize_financing([BorrowNeed("AAA", 1_200_000, entity="E1")], cps)
    assert sum(a.amount for a in result["allocations"]) == pytest.approx(800_000)
    assert result["unfilled"] == {"AAA": 400_000}
    assert result["entity_usage"] == {"E1": 800_000}


def test_counterparty_entity_mismatch_skipped():
    cps = [Counterparty(name="A", fee_bps=100.0, max_supply=1_000_000, entity="E2")]
    result = optimize_financing([BorrowNeed("AAA", 100_000, entity="E1")], cps)
    assert result["allocations"] == []
    assert result["unfilled"] == {"AAA": 100_000}


def test_optimizer_is_cheaper_than_naive_split():
    cps = _counterparties()
    optimized = optimize_financing([BorrowNeed("AAA", 2_000_000)], cps)
    naive_cost = 2_000_000 * 0.04  # all from the most expensive counterparty
    assert optimized["total_cost"] < naive_cost


def test_empty_needs():
    result = optimize_financing([], _counterparties())
    assert result["allocations"] == []
    assert result["total_cost"] == pytest.approx(0.0)
    assert result["unfilled"] == {}
