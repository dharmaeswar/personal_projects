"""Yield-management pricing tests: demand, tactics, optimization, caps."""
from decimal import Decimal

import pytest

from shopper_pricing.yield_mgmt import (
    Nameplate, IncentiveTactic, NO_INCENTIVE,
    forecast_demand, evaluate_plan, optimize_nameplate,
    compare_tactics, optimize_portfolio, demo,
)

PLATE = Nameplate("Test", Decimal("40000"), Decimal("34000"), 10000, -2.0, 10000)
REBATE = IncentiveTactic("Cash rebate $1,500", Decimal("1500"), Decimal("1500"))
SUBVENTION = IncentiveTactic("APR subvention", Decimal("1200"), Decimal("900"))


def test_demand_falls_when_price_rises():
    assert forecast_demand(PLATE, Decimal("44000")) < 10000
    assert forecast_demand(PLATE, Decimal("40000")) == 10000


def test_demand_rises_when_price_falls():
    assert forecast_demand(PLATE, Decimal("36000")) > 10000


def test_demand_never_negative():
    assert forecast_demand(PLATE, Decimal("200000")) == 0


def test_bad_inputs_rejected():
    with pytest.raises(ValueError):
        Nameplate("X", Decimal("40000"), Decimal("34000"), 100, 0.5, 100)
    with pytest.raises(ValueError):
        forecast_demand(PLATE, Decimal("0"))
    with pytest.raises(ValueError):
        evaluate_plan(PLATE, Decimal("40000"),
                      IncentiveTactic("Too big", Decimal("50000"), Decimal("1")))


def test_plan_math_base_case():
    plan = evaluate_plan(PLATE, Decimal("40000"))
    assert plan.units_sold == 10000
    assert plan.margin_per_unit == Decimal("6000.00")
    assert plan.contribution == Decimal("60000000.00")
    assert plan.revenue == Decimal("400000000.00")


def test_production_cap_limits_units():
    capped = Nameplate("C", Decimal("40000"), Decimal("34000"), 10000, -2.0, 4000)
    plan = evaluate_plan(capped, Decimal("36000"))  # demand rises above cap
    assert plan.demand == 12000
    assert plan.units_sold == 4000


def test_rebate_costs_margin_but_lifts_demand():
    base = evaluate_plan(PLATE, Decimal("40000"))
    with_rebate = evaluate_plan(PLATE, Decimal("40000"), REBATE)
    assert with_rebate.demand > base.demand
    assert with_rebate.margin_per_unit < base.margin_per_unit


def test_compare_tactics_sorted_by_contribution():
    ranked = compare_tactics(PLATE, [NO_INCENTIVE, REBATE, SUBVENTION])
    assert ranked[0].contribution >= ranked[-1].contribution
    assert {p.tactic for p in ranked} == {"No incentive", "Cash rebate $1,500", "APR subvention"}


def test_optimizer_beats_base_case():
    best = optimize_nameplate(PLATE, [NO_INCENTIVE, REBATE, SUBVENTION])
    base = evaluate_plan(PLATE, Decimal("40000"))
    assert best.contribution >= base.contribution
    assert best.units_sold <= PLATE.production_cap


def test_portfolio_respects_total_cap():
    plates = [
        Nameplate("A", Decimal("40000"), Decimal("34000"), 10000, -2.0, 10000),
        Nameplate("B", Decimal("30000"), Decimal("26000"), 8000, -2.0, 8000),
    ]
    plans, total = optimize_portfolio(plates, [NO_INCENTIVE], 12000)
    assert sum(p.units_sold for p in plans) <= 12000
    assert total == sum((p.contribution for p in plans), Decimal("0.00"))


def test_portfolio_keeps_units_when_cap_is_loose():
    plates = [Nameplate("A", Decimal("40000"), Decimal("34000"), 10000, -2.0, 10000)]
    plans, _ = optimize_portfolio(plates, [NO_INCENTIVE], 50000)
    assert plans[0].units_sold == plans[0].demand or plans[0].units_sold == 10000


def test_demo_runs_and_improves_on_base():
    out = demo()
    assert out["optimized_total"] >= out["base_total"]
    assert len(out["optimized"]) == 3
    assert sum(p.units_sold for p in out["optimized"]) <= 24000
