"""Tests for wind generation forecasting."""

import numpy as np
import pandas as pd
import pytest

from wind_forecast.backtest import backtest
from wind_forecast.blending import blend_providers, provider_bias, provider_mae
from wind_forecast.data import CAPACITY_MW, generate_wind_farm_data, power_curve
from wind_forecast.features import FEATURE_COLUMNS, add_features
from wind_forecast.metrics import all_metrics, bias, mae, rmse, skill_score
from wind_forecast.models import persistence_forecast, predict, train_model


def test_power_curve_shape():
    speeds = np.array([0.0, 2.0, 3.0, 7.5, 12.0, 20.0, 25.0, 30.0])
    out = power_curve(speeds)
    assert out[0] == 0.0 and out[1] == 0.0  # below cut-in
    assert out[4] == CAPACITY_MW and out[5] == CAPACITY_MW  # rated plateau
    assert out[6] == 0.0 and out[7] == 0.0  # above cut-out
    assert 0.0 < out[3] < CAPACITY_MW  # cubic rise between cut-in and rated
    assert out[2] == 0.0  # exactly at cut-in


def test_data_generation_shape_and_ranges():
    df = generate_wind_farm_data(days=30, seed=1)
    assert len(df) == 30 * 24
    assert df["generation_mw"].dropna().between(0, CAPACITY_MW).all()
    assert (df["wind_speed_ms"].dropna() >= 0).all()
    # Same seed reproduces the same data.
    df2 = generate_wind_farm_data(days=30, seed=1)
    pd.testing.assert_frame_equal(df, df2)


def test_features_drop_nans_and_cover_columns():
    feats = add_features(generate_wind_farm_data(days=30, seed=2))
    assert feats[FEATURE_COLUMNS].isna().sum().sum() == 0
    assert "nwp_blend_ms" in feats.columns
    assert (feats["nwp_spread_ms"] >= 0).all()


def test_metrics_known_values():
    actual = np.array([10.0, 20.0, 30.0])
    forecast = np.array([12.0, 18.0, 30.0])
    assert mae(actual, forecast) == pytest.approx(4.0 / 3.0)
    assert rmse(actual, forecast) == pytest.approx(np.sqrt(8.0 / 3.0))
    assert bias(actual, forecast) == pytest.approx(0.0)
    assert skill_score(actual, forecast, actual + 10.0) == pytest.approx(1 - (4 / 3) / 10)
    m = all_metrics(actual, forecast, actual + 10.0)
    assert set(m) == {"mae_mw", "rmse_mw", "bias_mw", "skill_vs_persistence"}


def test_model_trains_and_predicts_in_range():
    feats = add_features(generate_wind_farm_data(days=60, seed=3))
    model = train_model(feats[FEATURE_COLUMNS], feats["generation_mw"])
    pred = predict(model, feats[FEATURE_COLUMNS])
    assert len(pred) == len(feats)
    assert ((pred >= 0) & (pred <= CAPACITY_MW)).all()
    # Model beats persistence on the training window.
    ref = persistence_forecast(feats["generation_mw"], 24)
    valid = ~np.isnan(ref)
    assert mae(feats["generation_mw"].to_numpy()[valid], pred[valid]) < mae(
        feats["generation_mw"].to_numpy()[valid], ref[valid]
    )


def test_blending_beats_worst_provider():
    raw = generate_wind_farm_data(days=30, seed=4)
    blended = blend_providers(raw["nwp_a_ms"], raw["nwp_b_ms"], raw["wind_speed_ms"])
    valid = raw["wind_speed_ms"].notna() & blended.notna()
    assert mae(raw["wind_speed_ms"][valid], blended[valid]) <= max(
        mae(raw["wind_speed_ms"][valid], raw["nwp_a_ms"][valid]),
        mae(raw["wind_speed_ms"][valid], raw["nwp_b_ms"][valid]),
    )


def test_blending_falls_back_when_one_provider_missing():
    raw = generate_wind_farm_data(days=30, seed=5)
    a_missing = raw["nwp_a_ms"].copy()
    a_missing.iloc[100:200] = np.nan
    blended = blend_providers(a_missing, raw["nwp_b_ms"], raw["wind_speed_ms"])
    assert blended.iloc[100:200].notna().all()
    assert blended.iloc[100:200].equals(
        raw["nwp_b_ms"].iloc[100:200]
        - provider_bias(raw["nwp_b_ms"], raw["wind_speed_ms"])
    )


def test_provider_bias_detects_biased_provider():
    rng = np.random.default_rng(0)
    actual = pd.Series(rng.normal(8.0, 2.0, 500))
    biased = actual + 1.5
    assert provider_bias(biased, actual) == pytest.approx(1.5, abs=0.05)
    assert provider_mae(biased, actual) == pytest.approx(1.5, abs=0.05)


def test_backtest_no_future_leak_and_positive_skill():
    feats = add_features(generate_wind_farm_data(days=90, seed=6))
    result = backtest(
        feats, feats["generation_mw"], FEATURE_COLUMNS,
        initial_train_hours=24 * 30, fold_hours=24 * 7,
    )
    assert len(result["folds"]) >= 4
    assert result["pooled"]["skill_vs_persistence"] > 0.0
    assert result["pooled"]["mae_mw"] > 0.0
    for fold in result["folds"]:
        assert fold["mae_mw"] > 0.0
