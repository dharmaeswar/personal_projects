"""Tests for execution-quality monitoring. Hand-computed: a buy at
100.10 against a 100.00 arrival mid is +10 bps; a sell at 99.90
against the same mid is also +10 bps (signed so positive is worse);
a buy at 99.90 is -10 bps (price improvement)."""

import pytest

from fi_trading.execution_quality import ExecutionQuality, QualityFill


def test_slippage_sign_convention():
    q = ExecutionQuality()
    buy_worse = QualityFill("UST-10Y", "BUY", 100.10, 100, 100.00, "TWAP")
    assert q.slippage_bps(buy_worse) == pytest.approx(10.0)
    sell_worse = QualityFill("UST-10Y", "SELL", 99.90, 100, 100.00, "TWAP")
    assert q.slippage_bps(sell_worse) == pytest.approx(10.0)
    buy_better = QualityFill("UST-10Y", "BUY", 99.90, 100, 100.00, "TWAP")
    assert q.slippage_bps(buy_better) == pytest.approx(-10.0)


def test_alert_fires_only_above_threshold():
    q = ExecutionQuality(alert_threshold_bps=10.0)
    at_threshold = QualityFill("UST-10Y", "BUY", 100.10, 100, 100.00, "TWAP")
    assert q.add_fill(at_threshold) is None  # exactly 10 bps: no alert
    over = QualityFill("UST-10Y", "BUY", 100.11, 100, 100.00, "VWAP")
    alert = q.add_fill(over)
    assert alert is not None
    assert alert["type"] == "SLIPPAGE_BREACH"
    assert alert["slippage_bps"] == 11.0
    assert alert["algo"] == "VWAP"
    assert len(q.alerts()) == 1


def test_average_slippage_and_fill_rate():
    q = ExecutionQuality()
    q.add_fill(QualityFill("UST-10Y", "BUY", 100.10, 100, 100.00, "TWAP"))
    q.add_fill(QualityFill("UST-10Y", "BUY", 100.20, 100, 100.00, "TWAP"))
    assert q.average_slippage_bps() == pytest.approx(15.0)
    assert q.average_slippage_bps(symbol="UST-5Y") == 0.0
    assert q.fill_rate(1000, 800) == 0.8
    assert q.fill_rate(0, 0) == 0.0
    assert q.fill_rate(100, 150) == 1.0


def test_algo_ranking_picks_lowest_slippage():
    q = ExecutionQuality()
    q.add_fill(QualityFill("UST-10Y", "BUY", 100.05, 100, 100.00, "TWAP"))
    q.add_fill(QualityFill("UST-10Y", "BUY", 100.02, 100, 100.00, "VWAP"))
    q.add_fill(QualityFill("UST-10Y", "BUY", 100.08, 100, 100.00, "LIMIT"))
    ranking = q.algo_ranking()
    assert [row[0] for row in ranking] == ["VWAP", "TWAP", "LIMIT"]
    assert ranking[0][1] == pytest.approx(2.0)
    assert ranking[0][2] == 1
    assert q.best_algo() == "VWAP"
    assert q.best_algo() is not None
    assert ExecutionQuality().best_algo() is None


def test_summary_counts():
    q = ExecutionQuality(alert_threshold_bps=10.0)
    q.add_fill(QualityFill("UST-10Y", "BUY", 100.10, 100, 100.00, "TWAP"))
    q.add_fill(QualityFill("UST-10Y", "BUY", 100.20, 100, 100.00, "VWAP"))
    summary = q.summary()
    assert summary["fills"] == 2
    assert summary["avg_slippage_bps"] == pytest.approx(15.0)
    assert summary["breaches"] == 1
    assert summary["best_algo"] == "TWAP"
