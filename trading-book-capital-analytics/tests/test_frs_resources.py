"""Tests for capital.frs_resources — FRS funding / collateral / margin analytics."""

import pytest

from capital.frs_resources import (
    FundingTrade,
    NettingSet,
    allocate_collateral,
    call_probability,
    cross_ccp_margin,
    cross_margin_benefit,
    embedded_option_value,
    expected_funded_life,
    exposure_vs_limits,
    liquidity_valuation_adjustment,
    rwa_attribution,
    separate_ccp_margin,
)
from capital.trades import build_book

RATES = [0.02, 0.03, 0.04, 0.05, 0.06]  # deterministic scenario rates at the call date


def _funding_trade(**kw):
    base = dict(
        trade_id="F1",
        notional=100_000_000.0,
        maturity_years=5.0,
        funding_spread_bps=50.0,
    )
    base.update(kw)
    return FundingTrade(**base)


# --- LVA and embedded optionality ------------------------------------------

def test_lva_zero_spread_is_zero():
    t = _funding_trade(funding_spread_bps=0.0)
    assert liquidity_valuation_adjustment(t, 80_000_000.0, RATES) == 0.0


def test_lva_scales_with_spread_and_exposure():
    t = _funding_trade()
    base = liquidity_valuation_adjustment(t, 80_000_000.0, RATES)
    doubled = liquidity_valuation_adjustment(_funding_trade(funding_spread_bps=100.0), 80_000_000.0, RATES)
    assert doubled == pytest.approx(2 * base)
    assert liquidity_valuation_adjustment(t, 40_000_000.0, RATES) == pytest.approx(base / 2)


def test_call_probability_counts_scenarios_below_strike():
    t = _funding_trade(callable=True, call_date_years=1.0, call_rate=0.04)
    # rates below 0.04: 0.02, 0.03 -> 2 of 5
    assert call_probability(t, RATES) == pytest.approx(0.4)


def test_call_probability_zero_for_non_callable():
    assert call_probability(_funding_trade(), RATES) == 0.0


def test_expected_life_blends_call_and_maturity():
    t = _funding_trade(callable=True, call_date_years=1.0, call_rate=0.04)
    # 0.4 * 1y + 0.6 * 5y = 3.4y
    assert expected_funded_life(t, RATES) == pytest.approx(3.4)


def test_expected_life_is_maturity_when_never_called():
    t = _funding_trade(callable=True, call_date_years=1.0, call_rate=0.01)
    assert expected_funded_life(t, RATES) == pytest.approx(5.0)


def test_expected_life_is_call_date_when_always_called():
    t = _funding_trade(callable=True, call_date_years=1.0, call_rate=0.99)
    assert expected_funded_life(t, RATES) == pytest.approx(1.0)


def test_callable_lva_below_plain_lva():
    t = _funding_trade(callable=True, call_date_years=1.0, call_rate=0.04)
    plain = liquidity_valuation_adjustment(_funding_trade(), 80_000_000.0, RATES)
    assert liquidity_valuation_adjustment(t, 80_000_000.0, RATES) < plain


def test_embedded_option_value_is_lva_saved():
    t = _funding_trade(callable=True, call_date_years=1.0, call_rate=0.04)
    plain = liquidity_valuation_adjustment(_funding_trade(), 80_000_000.0, RATES)
    called = liquidity_valuation_adjustment(t, 80_000_000.0, RATES)
    assert embedded_option_value(t, 80_000_000.0, RATES) == pytest.approx(plain - called)
    assert embedded_option_value(t, 80_000_000.0, RATES) > 0


def test_embedded_option_value_zero_for_plain_trade():
    assert embedded_option_value(_funding_trade(), 80_000_000.0, RATES) == 0.0


# --- Collateral allocation ---------------------------------------------------

def _sets():
    return [
        NettingSet("Rates", 50_000_000.0, 0.02, 0.05, 120.0),
        NettingSet("Credit", 40_000_000.0, 0.05, 0.10, 200.0),
        NettingSet("Equities", 30_000_000.0, 0.10, 0.20, 80.0),
    ]


def test_full_pool_covers_everything():
    result = allocate_collateral(_sets(), 200_000_000.0)
    assert result["unmet_exposure"] == pytest.approx(0.0)
    assert result["collateral_left"] > 0


def test_scarce_pool_goes_to_highest_funding_cost_first():
    result = allocate_collateral(_sets(), 20_000_000.0)
    # Credit (200bps) is filled before Rates (120bps) and Equities (80bps).
    assert result["allocation"]["Credit"] > 0
    assert result["allocation"]["Rates"] == pytest.approx(0.0)
    assert result["allocation"]["Equities"] == pytest.approx(0.0)
    assert result["unmet_exposure"] > 0


def test_haircut_reduces_effective_coverage():
    result = allocate_collateral(_sets(), 200_000_000.0)
    # Equities haircut 10%: covering 30m needs 30m / 0.9 posted.
    assert result["allocation"]["Equities"] == pytest.approx(30_000_000.0 / 0.9)


def test_stress_covers_less_than_base():
    base = allocate_collateral(_sets(), 100_000_000.0, stress=False)
    stressed = allocate_collateral(_sets(), 100_000_000.0, stress=True)
    assert stressed["unmet_exposure"] > base["unmet_exposure"]
    assert stressed["funding_cost_saved"] < base["funding_cost_saved"]


def test_empty_pool_leaves_everything_unmet():
    result = allocate_collateral(_sets(), 0.0)
    assert result["unmet_exposure"] == pytest.approx(120_000_000.0)
    assert result["funding_cost_saved"] == pytest.approx(0.0)


# --- Cross-CCP margin --------------------------------------------------------

def test_offsetting_exposures_net_across_ccps():
    exposures = {"CCP-A": 100_000_000.0, "CCP-B": -80_000_000.0}
    rates = {"CCP-A": 0.05, "CCP-B": 0.05}
    assert cross_ccp_margin(exposures, rates) < separate_ccp_margin(exposures, rates)
    assert cross_margin_benefit(exposures, rates) == pytest.approx(1 - (20_000_000.0 * 0.05) / (180_000_000.0 * 0.05))


def test_same_direction_exposures_get_no_benefit():
    exposures = {"CCP-A": 100_000_000.0, "CCP-B": 80_000_000.0}
    rates = {"CCP-A": 0.05, "CCP-B": 0.05}
    assert cross_ccp_margin(exposures, rates) == pytest.approx(separate_ccp_margin(exposures, rates))
    assert cross_margin_benefit(exposures, rates) == pytest.approx(0.0)


def test_empty_exposures_zero_margin():
    assert cross_ccp_margin({}, {}) == 0.0
    assert cross_margin_benefit({}, {}) == 0.0


# --- Exposure vs limits -------------------------------------------------------

def test_breach_flagged_only_above_limit():
    rows = exposure_vs_limits({"Rates": 90.0, "Credit": 110.0}, {"Rates": 100.0, "Credit": 100.0})
    by_business = {r["business"]: r for r in rows}
    assert by_business["Rates"]["breach"] is False
    assert by_business["Rates"]["utilisation"] == pytest.approx(0.9)
    assert by_business["Credit"]["breach"] is True
    assert by_business["Credit"]["utilisation"] == pytest.approx(1.1)


def test_business_without_limit_is_reported_not_dropped():
    rows = exposure_vs_limits({"FX": 50.0}, {"Rates": 100.0})
    by_business = {r["business"]: r for r in rows}
    assert by_business["FX"]["limit"] is None
    assert by_business["FX"]["breach"] is False


# --- RWA attribution ----------------------------------------------------------

def test_rwa_attribution_covers_every_desk():
    book = build_book()
    attr = rwa_attribution(book)
    assert set(attr) == {"Rates", "FX", "Equities", "Credit", "Commodities"}
    for desk, values in attr.items():
        assert values["rwa"] > 0
        assert values["capital"] == pytest.approx(0.08 * values["rwa"])
