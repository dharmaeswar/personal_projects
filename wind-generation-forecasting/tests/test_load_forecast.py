"""Tests for the electricity load forecaster."""

import numpy as np
import pandas as pd

from wind_forecast.backtest import backtest
from wind_forecast.load import (
    LOAD_FEATURE_COLUMNS,
    PEAK_MW,
    add_load_features,
    generate_load_data,
    predict_load,
)
from wind_forecast.models import train_model


def test_load_data_shape_and_bounds():
    df = generate_load_data(days=30, seed=123)
    assert len(df) == 30 * 24
    assert set(df.columns) == {"timestamp", "temperature_c", "load_mw"}
    assert df["load_mw"].min() >= 150.0
    assert df["load_mw"].max() <= PEAK_MW
    assert df["load_mw"].isna().sum() == 0


def test_weekends_run_lower_than_weekdays():
    df = generate_load_data(days=60, seed=123)
    weekend_mean = df.loc[df["timestamp"].dt.dayofweek >= 5, "load_mw"].mean()
    weekday_mean = df.loc[df["timestamp"].dt.dayofweek < 5, "load_mw"].mean()
    assert weekend_mean < weekday_mean


def test_cold_hours_draw_more_than_mild_hours():
    df = generate_load_data(days=60, seed=123)
    cold = df.loc[df["temperature_c"] < 5, "load_mw"].mean()
    mild = df.loc[(df["temperature_c"] >= 15) & (df["temperature_c"] <= 20), "load_mw"].mean()
    assert cold > mild


def test_load_features_have_no_nans_and_expected_columns():
    feats = add_load_features(generate_load_data(days=30, seed=123))
    assert feats.isna().sum().sum() == 0
    for col in LOAD_FEATURE_COLUMNS:
        assert col in feats.columns
    # 168h lag drops the first week of rows.
    assert len(feats) == 30 * 24 - 168


def test_load_model_beats_persistence_on_small_backtest():
    feats = add_load_features(generate_load_data(days=45, seed=123))
    result = backtest(
        feats,
        feats["load_mw"],
        LOAD_FEATURE_COLUMNS,
        initial_train_hours=24 * 14,
        fold_hours=24 * 7,
        clip_hi=PEAK_MW,
    )
    assert len(result["folds"]) == 3
    assert result["pooled"]["skill_vs_persistence"] > 0.0
    assert result["pooled"]["mae_mw"] < 60.0


def test_predict_load_clips_to_physical_range():
    feats = add_load_features(generate_load_data(days=30, seed=123))
    model = train_model(feats[LOAD_FEATURE_COLUMNS], feats["load_mw"])
    pred = predict_load(model, feats[LOAD_FEATURE_COLUMNS])
    assert np.isfinite(pred).all()
    assert pred.min() >= 0.0
    assert pred.max() <= PEAK_MW
