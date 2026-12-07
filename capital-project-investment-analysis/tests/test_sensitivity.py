"""Tests for scenario table and one-way sensitivity."""

from investment_analysis.cashflows import ProjectCashFlows, npv
from investment_analysis.sensitivity import one_way_sensitivity, scenario_table


def test_scenario_ordering():
    p = ProjectCashFlows()
    rows = {r["scenario"]: r for r in scenario_table(p)}
    assert set(rows) == {"downside", "base", "upside"}
    assert rows["downside"]["npv"] < rows["base"]["npv"] < rows["upside"]["npv"]
    assert rows["downside"]["irr"] < rows["base"]["irr"] < rows["upside"]["irr"]


def test_base_scenario_matches_direct_npv():
    p = ProjectCashFlows()
    rows = {r["scenario"]: r for r in scenario_table(p)}
    assert rows["base"]["npv"] == npv(p.cashflows(), p.discount_rate)


def test_sensitivity_ranked_by_swing_descending():
    p = ProjectCashFlows()
    rows = one_way_sensitivity(p)
    swings = [r["swing"] for r in rows]
    assert swings == sorted(swings, reverse=True)
    assert len(rows) == 5  # one row per driver


def test_sensitivity_brackets_base_npv():
    p = ProjectCashFlows()
    for row in one_way_sensitivity(p):
        lo, hi = min(row["npv_low"], row["npv_high"]), max(row["npv_low"], row["npv_high"])
        assert lo <= row["base_npv"] <= hi


def test_margin_is_top_driver():
    # Margin moves gross cash flow directly, so it should outrank opex.
    p = ProjectCashFlows()
    rows = {r["driver"]: r for r in one_way_sensitivity(p)}
    assert rows["margin"]["swing"] > rows["fixed_opex"]["swing"]
