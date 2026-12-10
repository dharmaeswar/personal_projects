"""Tests for guarantee checks and savings accounting."""

import pytest

from pbm_pricing.data import baseline_prices, build_drug_table, total_plan_cost_cents
from pbm_pricing.guarantees import (
    check_guarantee,
    per_drug_savings,
    savings_vs_baseline,
)
from pbm_pricing.optimizer import optimize_prices


def test_check_guarantee_pass_and_fail():
    ok = check_guarantee(100.0, 120.0)
    assert ok["guarantee_met"] is True
    assert ok["headroom_dollars"] == pytest.approx(0.20)
    missed = check_guarantee(130.0, 120.0)
    assert missed["guarantee_met"] is False
    assert missed["headroom_dollars"] == pytest.approx(-0.10)


def test_savings_vs_baseline_math():
    out = savings_vs_baseline(1_000_000, 850_000)
    assert out["savings_dollars"] == pytest.approx(1500.0)
    assert out["savings_pct"] == pytest.approx(15.0)
    assert out["baseline_dollars"] == pytest.approx(10000.0)


def test_per_drug_savings_sums_to_total():
    drugs = build_drug_table()
    baseline = baseline_prices(drugs)
    baseline_cost = total_plan_cost_cents(drugs, baseline.to_numpy())
    guarantee = 0.95 * baseline_cost / float(drugs["claims"].sum())
    result = optimize_prices(drugs, baseline_cost, guarantee)
    table = per_drug_savings(drugs, baseline, result.prices_cents)
    assert len(table) == 12
    assert table["savings_cents"].sum() == pytest.approx(result.savings_cents)
    assert (table["discount_pct"] >= 0).all()
    assert (table["discount_pct"] <= 100).all()
