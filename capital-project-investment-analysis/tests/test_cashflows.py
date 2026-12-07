"""Tests for cash flows, NPV, IRR and payback."""

import math

import pytest

from investment_analysis.cashflows import (
    ProjectCashFlows, discounted_payback_period, irr, npv,
    payback_period)


def test_npv_zero_rate_is_sum():
    assert npv([-100.0, 60.0, 60.0], 0.0) == pytest.approx(20.0)


def test_npv_discounts_later_years():
    assert npv([0.0, 110.0], 0.10) == pytest.approx(100.0)


def test_irr_simple_case():
    # -100 now, +110 in one year -> IRR exactly 10%.
    assert irr([-100.0, 110.0]) == pytest.approx(0.10, abs=1e-6)


def test_irr_no_sign_change_raises():
    with pytest.raises(ValueError):
        irr([10.0, 20.0, 30.0])


def test_payback_fractional_year():
    # -100, +40, +40, +40 -> payback 2.5 years.
    assert payback_period([-100.0, 40.0, 40.0, 40.0]) == pytest.approx(2.5)


def test_payback_never_returns_none():
    assert payback_period([-100.0, 10.0, 10.0]) is None


def test_discounted_payback_later_than_simple():
    flows = [-100.0, 60.0, 60.0]
    assert discounted_payback_period(flows, 0.10) > payback_period(flows)


def test_project_cashflows_shape_and_capex():
    p = ProjectCashFlows()
    flows = p.cashflows()
    assert len(flows) == p.construction_years + p.operating_years
    assert flows[0] == pytest.approx(-110.0)  # $220mm over 2 years
    assert flows[1] == pytest.approx(-110.0)
    assert all(cf > 0 for cf in flows[2:])


def test_project_base_case_is_value_creating():
    p = ProjectCashFlows()
    flows = p.cashflows()
    assert npv(flows, p.discount_rate) > 0
    assert irr(flows) > p.discount_rate


def test_annual_operating_cashflow_matches_hand_calc():
    # gross = 24 kbpd * 365 * $11.50 / 1000 = $100.74mm
    # ebit = 100.74 - 48 opex - 14.6667 depreciation = 38.0733
    # cash = 38.0733 * 0.79 + 14.6667 = 44.7446
    p = ProjectCashFlows()
    assert p.annual_operating_cashflow() == pytest.approx(44.7446, abs=1e-4)


def test_higher_margin_raises_npv():
    p = ProjectCashFlows()
    base = npv(p.cashflows(), p.discount_rate)
    high = npv(p.cashflows(margin=13.0), p.discount_rate)
    assert high > base


def test_higher_capex_lowers_npv():
    p = ProjectCashFlows()
    base = npv(p.cashflows(), p.discount_rate)
    high = npv(p.cashflows(capex_total=500.0), p.discount_rate)
    assert high < base
