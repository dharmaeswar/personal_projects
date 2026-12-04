import pytest

from options.backtest import delta_hedged_straddle, run_study
from options.data import simulate_underlying
from options.search import best_parameters, search_parameters


def test_search_covers_full_grid():
    prices = simulate_underlying(seed=42)
    ranked = search_parameters(prices, expiries=(30, 60),
                               hedge_intervals=(1, 3, 5))
    assert len(ranked) == 6  # 2 expiries x 3 hedge intervals
    combos = {(r["expiry_days"], r["hedge_every"]) for r in ranked}
    assert combos == {(30, 1), (30, 3), (30, 5),
                      (60, 1), (60, 3), (60, 5)}
    for r in ranked:
        assert r["trades"] > 0
        assert r["wins"] <= r["trades"]


def test_search_ranked_best_first():
    prices = simulate_underlying(seed=42)
    ranked = search_parameters(prices, expiries=(30, 60),
                               hedge_intervals=(1, 3, 5))
    sharpes = [r["avg_sharpe"] for r in ranked]
    assert sharpes == sorted(sharpes, reverse=True)
    assert best_parameters(ranked) is ranked[0]


def test_hedge_every_one_matches_daily_default():
    prices = simulate_underlying(seed=42)
    daily = delta_hedged_straddle(prices, expiry_days=30)
    explicit = delta_hedged_straddle(prices, expiry_days=30, hedge_every=1)
    assert explicit["pnl_series"] == daily["pnl_series"]
    assert explicit["total_pnl"] == daily["total_pnl"]


def test_hedge_every_changes_results():
    prices = simulate_underlying(seed=42)
    daily = delta_hedged_straddle(prices, expiry_days=30)
    weekly = delta_hedged_straddle(prices, expiry_days=30, hedge_every=5)
    # Fewer hedge trades, different risk: the P&L must differ.
    assert weekly["total_pnl"] != daily["total_pnl"]
    assert weekly["pnl_series"] != daily["pnl_series"]


def test_search_rejects_empty_grid():
    prices = simulate_underlying(seed=42)
    with pytest.raises(ValueError):
        search_parameters(prices, expiries=())
    with pytest.raises(ValueError):
        search_parameters(prices, hedge_intervals=())


def test_search_rejects_bad_hedge_interval():
    prices = simulate_underlying(seed=42)
    with pytest.raises(ValueError):
        delta_hedged_straddle(prices, expiry_days=30, hedge_every=0)
    with pytest.raises(ValueError):
        run_study(prices, expiry_days=30, hedge_every=0)
