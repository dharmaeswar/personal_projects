import numpy as np
import pandas as pd
import pytest

from sys_signal_research.ml_forecast import (
    ModelRegistry, backtest_ml_signal, build_features, evaluate_forecast,
    train_and_register, walk_forward_forecast,
)


def make_prices(n=800, seed=7, drift_signal=True):
    rng = np.random.default_rng(seed)
    rets = rng.normal(0, 0.01, n)
    if drift_signal:  # mild momentum so features carry some signal
        for i in range(5, n):
            rets[i] += 0.15 * rets[i - 1]
    return pd.Series(100 * np.exp(np.cumsum(rets)),
                     index=pd.date_range("2022-01-03", periods=n, freq="B"))


def test_features_point_in_time_no_future_leak():
    prices = make_prices()
    full = build_features(prices)
    truncated = build_features(prices.iloc[:400])
    pd.testing.assert_frame_equal(full.iloc[:400], truncated)


def test_walk_forward_out_of_sample_only():
    prices = make_prices()
    fc = walk_forward_forecast(prices, train_size=252, test_size=63)
    assert len(fc) > 300
    assert fc.index.min() > prices.index[252]
    assert fc[["prediction", "next_return"]].notna().all().all()


def test_parallel_folds_match_serial():
    prices = make_prices()
    serial = walk_forward_forecast(prices, workers=1)
    parallel = walk_forward_forecast(prices, workers=4)
    pd.testing.assert_frame_equal(serial, parallel)


def test_evaluate_forecast_metrics_sane():
    fc = walk_forward_forecast(make_prices())
    m = evaluate_forecast(fc)
    assert -1 <= m["ic"] <= 1 and 0 <= m["hit_rate"] <= 1
    assert 0 <= m["ic_p_value"] <= 1 and m["n"] == len(fc)


def test_perfect_forecast_scores_ic_one():
    fc = pd.DataFrame({"prediction": [0.01, -0.02, 0.03, -0.01],
                       "next_return": [0.01, -0.02, 0.03, -0.01]})
    m = evaluate_forecast(fc)
    assert m["ic"] == pytest.approx(1.0) and m["hit_rate"] == 1.0


def test_backtest_costs_reduce_return():
    fc = walk_forward_forecast(make_prices())
    free = backtest_ml_signal(fc, cost_bps=0)
    costly = backtest_ml_signal(fc, cost_bps=50)
    assert costly["total_return"] < free["total_return"]
    assert costly["max_drawdown"] <= 0 and costly["avg_daily_turnover"] >= 0


def test_registry_versioning_and_serving():
    prices = make_prices()
    reg = ModelRegistry()
    m1 = train_and_register(prices, reg, "v1")
    train_and_register(prices, reg, "v2")
    assert reg.versions() == ["v1", "v2"] and reg.latest().version == "v2"
    preds = m1.predict(build_features(prices).dropna().tail(5))
    assert len(preds) == 5 and np.isfinite(preds).all()
    assert "ic" in m1.metrics


def test_empty_registry_raises():
    with pytest.raises(KeyError):
        ModelRegistry().latest()


def test_too_little_data_raises():
    with pytest.raises(ValueError):
        walk_forward_forecast(make_prices(n=100), train_size=252)
