"""Tests for the universe and the end-to-end backtest."""

from sma.backtest import run_backtest
from sma.universe import benchmark_weights, generate_prices


def test_benchmark_weights_sum_to_one():
    weights = benchmark_weights()
    assert abs(sum(weights.values()) - 1.0) < 1e-9
    assert len(weights) == 41


def test_prices_are_positive_and_deterministic():
    first = generate_prices(seed=42)
    second = generate_prices(seed=42)
    assert first == second
    for path in first.values():
        assert len(path) == 253
        assert all(p > 0 for p in path)


def test_backtest_tracks_benchmark_and_harvests_losses():
    result = run_backtest(seed=42)
    # Tracking error stays inside a 2% annual budget.
    assert result["tracking_error"] < 0.02
    # A full year of seeded prices produces real harvested losses.
    assert result["realized_loss_harvested"] > 0
    assert result["harvest_count"] > 0
    assert result["rebalance_trade_count"] > 0
    # Tax alpha is positive: harvested losses are worth tax_rate each.
    assert result["tax_alpha"] > 0
    assert result["after_tax_return"] > result["pre_tax_return"]
    # Turnover stays bounded: under 100% of capital in one-way trades.
    # Active harvesting in a volatile seeded year trades more than a
    # buy-and-hold index, and the test pins that it stays in that band.
    assert result["turnover_pct_of_capital"] < 1.00


def test_backtest_is_deterministic():
    assert run_backtest(seed=42)["final_value"] == \
        run_backtest(seed=42)["final_value"]
