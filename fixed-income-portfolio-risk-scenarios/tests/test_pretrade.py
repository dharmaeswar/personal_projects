"""Tests for the pre-trade relative value module."""

import os

import pytest

from fi_risk import Bond, Portfolio, bootstrap_curve, load_portfolio
from fi_risk.pretrade import (evaluate_trade, implied_spread,
                              load_market_prices, pnl_attribution,
                              relative_value_screen,
                              seeded_spread_history, spread_zscore,
                              trade_flow_summary)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TENORS = [0.5, 1, 2, 3, 5, 7, 10, 20, 30]
PAR_YIELDS = [0.0380, 0.0390, 0.0395, 0.0400, 0.0410, 0.0420, 0.0430,
              0.0450, 0.0460]


@pytest.fixture(scope="module")
def curve():
    return bootstrap_curve(TENORS, PAR_YIELDS)


@pytest.fixture(scope="module")
def portfolio():
    return Portfolio(load_portfolio(os.path.join(HERE, "data",
                                                "portfolio.csv")))


@pytest.fixture(scope="module")
def market_prices():
    return load_market_prices(os.path.join(HERE, "data",
                                           "market_prices.csv"))


def test_market_prices_cover_every_bond(portfolio, market_prices):
    assert set(market_prices) == {b.bond_id for b in portfolio.bonds}
    assert all(50.0 < p < 115.0 for p in market_prices.values())


def test_implied_spread_round_trips_price(curve, portfolio):
    bond = next(b for b in portfolio.bonds if b.bond_id == "IG-C-10Y")
    spread = implied_spread(bond, curve, bond.price(curve))
    assert spread == pytest.approx(bond.spread_bp, abs=0.01)


def test_implied_spread_rises_when_market_price_falls(curve, portfolio):
    bond = next(b for b in portfolio.bonds if b.bond_id == "IG-C-10Y")
    base = bond.price(curve)
    assert implied_spread(bond, curve, base - 1.0) > bond.spread_bp
    assert implied_spread(bond, curve, base + 1.0) < bond.spread_bp


def test_screen_covers_all_bonds_and_sorts_cheapest_first(
        curve, portfolio, market_prices):
    rows = relative_value_screen(portfolio, curve, market_prices)
    assert len(rows) == len(portfolio.bonds)
    gaps = [r["gap_points"] for r in rows]
    assert gaps == sorted(gaps, reverse=True)
    assert rows[0]["verdict"] == "CHEAP"
    assert rows[-1]["verdict"] == "RICH"


def test_screen_verdicts_follow_gap_thresholds(
        curve, portfolio, market_prices):
    rows = relative_value_screen(portfolio, curve, market_prices)
    for row in rows:
        if row["gap_points"] >= 0.25:
            assert row["verdict"] == "CHEAP"
        elif row["gap_points"] <= -0.25:
            assert row["verdict"] == "RICH"
        else:
            assert row["verdict"] == "FAIR"


def test_screen_sector_zscore_is_finite(
        curve, portfolio, market_prices):
    rows = relative_value_screen(portfolio, curve, market_prices)
    for row in rows:
        assert row["spread_zscore"] == row["spread_zscore"]  # not NaN
        assert -5.0 < row["spread_zscore"] < 5.0


def test_evaluate_trade_buy_and_sell_are_mirror_images(
        curve, portfolio):
    bond = next(b for b in portfolio.bonds if b.bond_id == "IG-C-10Y")
    bought = evaluate_trade(bond, curve, 5_000_000, "buy")
    sold = evaluate_trade(bond, curve, 5_000_000, "sell")
    assert bought["price"] == pytest.approx(sold["price"])
    assert bought["dv01"] == pytest.approx(sold["dv01"])
    # Every scenario P&L flips sign; each side's worst is the minimum
    # of its own signed table, so the two worst scenarios differ.
    for b_row, s_row in zip(bought["scenarios"], sold["scenarios"]):
        assert b_row["name"] == s_row["name"]
        assert b_row["pnl"] == pytest.approx(-s_row["pnl"])
    assert bought["worst_scenario_pnl"] == pytest.approx(
        min(s["pnl"] for s in bought["scenarios"]))
    assert sold["worst_scenario_pnl"] == pytest.approx(
        min(s["pnl"] for s in sold["scenarios"]))
    assert bought["worst_scenario"] == "Credit spreads +200bp (severe)"
    assert sold["worst_scenario"] == "Parallel -100bp"


def test_evaluate_trade_worst_scenario_is_spread_shock(
        curve, portfolio):
    bond = next(b for b in portfolio.bonds if b.bond_id == "IG-C-10Y")
    result = evaluate_trade(bond, curve, 5_000_000, "buy")
    # A +200bp severe spread widening hurts this 10y corporate more
    # than a +100bp parallel rate rise.
    assert result["worst_scenario"] == "Credit spreads +200bp (severe)"
    assert result["worst_scenario_pnl"] == pytest.approx(-675_218, abs=1.0)
    assert result["duration"] == pytest.approx(7.56, abs=0.05)
    assert result["dv01"] > 0


def test_evaluate_trade_rejects_bad_side_or_face(curve, portfolio):
    bond = portfolio.bonds[0]
    with pytest.raises(ValueError):
        evaluate_trade(bond, curve, 1_000_000, "hold")
    with pytest.raises(ValueError):
        evaluate_trade(bond, curve, 0, "buy")


def test_trade_flow_summary_counts_and_net_flow():
    trades = [
        {"bond_id": "IG-A-5Y", "sector": "Investment Grade Corporate",
         "side": "buy", "face": 5_000_000, "price": 99.05},
        {"bond_id": "IG-B-7Y", "sector": "Investment Grade Corporate",
         "side": "sell", "face": 2_000_000, "price": 99.15},
        {"bond_id": "MBS-30Y-A", "sector": "Agency MBS",
         "side": "buy", "face": 9_000_000, "price": 100.55},
    ]
    summary = trade_flow_summary(trades)
    assert summary["count"] == 3
    assert summary["total_face"] == 16_000_000
    assert summary["buy_count"] == 2
    assert summary["sell_count"] == 1
    assert summary["net_flow_by_sector"][
        "Investment Grade Corporate"] == 3_000_000
    assert summary["net_flow_by_sector"]["Agency MBS"] == 9_000_000
    assert summary["largest_trade"]["bond_id"] == "MBS-30Y-A"


def test_pnl_attribution_legs_reconcile(curve, portfolio):
    bond = next(b for b in portfolio.bonds if b.bond_id == "IG-C-10Y")
    result = pnl_attribution(bond, curve, 5_000_000, 30, 25.0, 10.0)
    legs = (result["carry"] + result["rate_pnl"]
            + result["spread_pnl"] + result["residual"])
    assert result["total_pnl"] == pytest.approx(legs, abs=0.01)
    # 30 days of 5.5% coupon on $5mm is about $22.6k of carry.
    assert result["carry"] == pytest.approx(22_602.74, abs=0.01)
    # Yields up and spreads wider both lose money on a long position.
    assert result["rate_pnl"] < 0
    assert result["spread_pnl"] < 0
    assert result["total_pnl"] < 0


def test_pnl_attribution_zero_moves_is_carry_only(curve, portfolio):
    bond = next(b for b in portfolio.bonds if b.bond_id == "UST-10Y")
    result = pnl_attribution(bond, curve, 1_000_000, 30, 0.0, 0.0)
    assert result["rate_pnl"] == pytest.approx(0.0, abs=0.01)
    assert result["spread_pnl"] == pytest.approx(0.0, abs=0.01)
    assert result["total_pnl"] == pytest.approx(result["carry"])


def test_seeded_spread_history_is_deterministic():
    first = seeded_spread_history(7, 60, 150.0, 5.0)
    second = seeded_spread_history(7, 60, 150.0, 5.0)
    assert first == second
    assert len(first) == 60
    assert seeded_spread_history(8, 60, 150.0, 5.0) != first


def test_spread_zscore_marks_wide_spread_as_positive():
    history = seeded_spread_history(7, 60, 150.0, 5.0)
    assert spread_zscore(history, 200.0) > 2.0
    assert spread_zscore(history, 100.0) < -2.0
    assert spread_zscore(history, 150.0) == pytest.approx(0.0, abs=1.0)
