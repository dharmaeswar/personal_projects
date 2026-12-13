import math
import pytest
from insurance_loss_cost.strategy_ops import (
    Scenario, evaluate, rank, sensitivity, breakeven_bind_rate, funnel_bottleneck)

BASE = Scenario("baseline", 10000, 0.20, 1800, 0.65, 0.25, 120)
PRICE_UP = Scenario("price+5%", 10000, 0.18, 1890, 0.62, 0.25, 120)
GROWTH = Scenario("growth push", 14000, 0.20, 1800, 0.68, 0.25, 200)

def test_evaluate_math():
    r = evaluate(BASE)
    assert r["policies"] == 2000
    assert r["earned_premium"] == 3_600_000
    assert r["combined_ratio"] == 0.90
    assert r["underwriting_profit"] == 3_600_000 * 0.10 - 240_000

def test_rank_orders_by_delta_and_flags():
    ranked = rank([BASE, PRICE_UP, GROWTH], "baseline")
    assert ranked[0]["profit_delta_vs_baseline"] >= ranked[1]["profit_delta_vs_baseline"]
    assert all("recommend" in r for r in ranked)

def test_combined_over_one_not_recommended():
    bad = Scenario("bad", 20000, 0.30, 1800, 0.85, 0.30, 50)
    assert rank([BASE, bad], "baseline")[0]["recommend"] is False

def test_sensitivity_monotonic_in_premium():
    pts = sensitivity(BASE, "avg_premium", [-100, 0, 100])
    assert pts[0][1] < pts[1][1] < pts[2][1]

def test_breakeven_negative_unit_economics():
    s = Scenario("x", 1000, 0.2, 1000, 0.80, 0.30, 100)
    assert math.isinf(breakeven_bind_rate(s))
    assert breakeven_bind_rate(BASE) == 0.0

def test_funnel_bottleneck():
    stages = {"visits": 100000, "quotes": 20000, "binds": 4000, "renewals": 3400}
    assert funnel_bottleneck(stages) == "visits->quotes"

def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        evaluate(Scenario("x", -1, 0.2, 1800, 0.6, 0.2, 100))
    with pytest.raises(KeyError):
        rank([BASE], "missing")
