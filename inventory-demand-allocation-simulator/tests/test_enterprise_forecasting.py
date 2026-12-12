import numpy as np
import pandas as pd

from inventory_ds.enterprise_forecasting import (
    add_features, aggregation_coherence, bias, croston_sba,
    generate_retail_series, rolling_origin_backtest, run_demo, wape)


def test_series_has_drivers_and_intermittent_skus():
    df = generate_retail_series(n_skus=8, n_days=120)
    assert len(df) == 8 * 120
    assert {"promo", "price", "holiday", "intermittent"} <= set(df.columns)
    inter = df[df["intermittent"]]
    assert (inter["units"] == 0).mean() > 0.5  # mostly zero demand


def test_features_do_not_leak_future():
    df = generate_retail_series(n_skus=4, n_days=90)
    feat = add_features(df)
    row = feat[(feat["sku"] == "SKU00")].iloc[40]
    past = df[(df["sku"] == "SKU00")].iloc[33]["units"]  # 7 days earlier
    assert row["lag_7"] == past
    # mutating today's units must not change today's features
    df2 = df.copy()
    df2.loc[df2.index[40], "units"] = 99999
    feat2 = add_features(df2)
    cols = ["lag_1", "lag_7", "roll_mean_7", "roll_mean_28"]
    assert np.allclose(feat.iloc[40][cols].astype(float), feat2.iloc[40][cols].astype(float), equal_nan=True)


def test_croston_sba_positive_and_zero_safe():
    assert croston_sba([0, 0, 0]) == 0.0
    assert croston_sba([0, 5, 0, 0, 4, 0, 6]) > 0


def test_metrics():
    assert wape([10, 10], [8, 12]) == 0.2
    assert bias([10, 10], [12, 12]) == 0.2
    assert bias([10, 10], [10, 10]) == 0.0


def test_backtest_models_beat_or_match_naive():
    df = generate_retail_series(n_skus=16, n_days=300)
    report = rolling_origin_backtest(df, horizon=14, n_folds=2)
    assert set(report) == {"seasonal_naive", "ridge",
                           "gradient_boosting", "croston_sba_intermittent"}
    assert report["gradient_boosting"]["wape"] < report["seasonal_naive"]["wape"]
    for m in report.values():
        assert 0 <= m["wape"] < 2 and abs(m["bias"]) < 1


def test_aggregation_and_demo():
    df = generate_retail_series(n_skus=8, n_days=60)
    assert aggregation_coherence(df)
    out = run_demo()
    assert out["rows"] == 24 * 400 and out["aggregation_coherent"]
