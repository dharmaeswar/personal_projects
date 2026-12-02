"""Tests for trade signals and the strategy-note report."""

from rates.curve import BENCHMARK_TENORS, curve_shape, fit_nelson_siegel
from rates.report import (
    SEEDED_10Y_HISTORY_PCT,
    SEEDED_PAR_YIELDS_PCT,
    analyse,
    strategy_note,
)
from rates.trades import (
    build_trade_list,
    butterfly_signal,
    curve_trade_signal,
    relative_value_screen,
)

YIELDS = [y / 100.0 for y in SEEDED_PAR_YIELDS_PCT]


def _fit():
    return fit_nelson_siegel(BENCHMARK_TENORS, YIELDS)


def test_relative_value_flags_are_consistent():
    fit = _fit()
    rows = relative_value_screen(BENCHMARK_TENORS, YIELDS, fit)
    assert len(rows) == len(BENCHMARK_TENORS)
    for row in rows:
        if row["residual_bp"] >= 3.0:
            assert row["flag"] == "CHEAP"
        elif row["residual_bp"] <= -3.0:
            assert row["flag"] == "RICH"
        else:
            assert row["flag"] == "FAIR"


def test_curve_trade_signal_branches():
    shape = {"2s10s_bp": 20.0}
    steep = curve_trade_signal(shape, -1.5)
    assert steep["trade"] == "2s10s steepener"
    flat = curve_trade_signal({"2s10s_bp": 150.0}, 1.5)
    assert flat["trade"] == "2s10s flattener"
    none = curve_trade_signal({"2s10s_bp": 50.0}, 0.0)
    assert none["trade"] == "no curve trade"


def test_butterfly_signal_branches():
    assert butterfly_signal({"2s5s10s_fly_bp": 12.0})["trade"].startswith(
        "2s5s10s butterfly")
    assert butterfly_signal({"2s5s10s_fly_bp": -12.0})["trade"].startswith(
        "2s5s10s butterfly")
    assert butterfly_signal({"2s5s10s_fly_bp": 2.0})["trade"] == (
        "no butterfly trade")


def test_trade_list_excludes_no_trade_placeholders():
    fit = _fit()
    shape = curve_shape(fit)
    trades = build_trade_list(BENCHMARK_TENORS, YIELDS, fit, shape, 0.0, 20.0)
    assert len(trades) >= 1
    assert all(t["trade"] not in ("no curve trade", "no butterfly trade")
               for t in trades)
    assert all(set(t) == {"trade", "direction", "rationale", "risk"}
               for t in trades)


def test_heavy_supply_adds_duration_trade():
    fit = _fit()
    shape = curve_shape(fit)
    trades = build_trade_list(BENCHMARK_TENORS, YIELDS, fit, shape, 0.0, 80.0)
    assert any("Duration underweight" in t["trade"] for t in trades)


def test_analyse_pipeline_and_note():
    result = analyse()
    assert result["fit"]["rmse_bp"] < 10.0  # seeded curve is smooth
    assert result["supply_stats"]["net_issuance_bn"] == 48.0
    assert 0.0 <= result["supply_score"] <= 100.0
    assert len(result["trades"]) >= 1
    note = strategy_note(result)
    for section in ("SUMMARY", "YIELD CURVE", "SUPPLY AND DEMAND",
                    "RELATIVE VALUE", "TRADE IDEAS", "RISKS"):
        assert section in note
    assert "10y yield" in note
    assert "synthetic" in note  # honest-data disclaimer present
