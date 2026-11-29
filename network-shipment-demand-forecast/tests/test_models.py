import numpy as np

from demand_forecast import data
from demand_forecast.features import FEATURES, build_features
from demand_forecast.integrate import integrate
from demand_forecast.models import (
    EnsembleModel,
    GradientBoostingModel,
    RidgeModel,
    SeasonalNaive,
    inverse_mape_weights,
    mape,
    rmse,
)


def _train_test():
    frame, _ = integrate(data.generate_network())
    feat = build_features(frame)
    X = feat[FEATURES].to_numpy(dtype=float)
    y = feat["shipments"].to_numpy(dtype=float)
    feat = feat.copy()
    feat["day_idx"] = feat.groupby("hub").cumcount()
    train = feat["day_idx"] <= 300
    test = feat["day_idx"] > 300
    return X, y, feat, train, test


def test_mape_and_rmse_known_values():
    assert mape(np.array([100.0, 200.0]), np.array([110.0, 180.0])) == 10.0
    assert rmse(np.array([100.0, 200.0]), np.array([110.0, 180.0])) > 0


def test_seasonal_naive_predicts_lag_7():
    X, y, feat, train, test = _train_test()
    model = SeasonalNaive().fit(X[train], y[train], feat[train])
    pred = model.predict(X[test], feat[test])
    assert np.allclose(pred, X[test][:, 0])
    assert (pred > 0).all()


def test_gradient_boosting_beats_naive_off_peak():
    # Fold-1 slice (days 251-300, no peak season): gradient boosting
    # beats the seasonal naive. Ridge is near-tied with naive here
    # (6.72% vs 6.68% MAPE) — it earns its place in the ensemble in
    # the peak-season fold, where it is the most stable model.
    X, y, feat, train, test = _train_test()
    train = feat["day_idx"] <= 250
    test = (feat["day_idx"] > 250) & (feat["day_idx"] <= 300)
    naive = SeasonalNaive().fit(X[train], y[train], feat[train])
    ridge = RidgeModel().fit(X[train], y[train], feat[train])
    gbm = GradientBoostingModel().fit(X[train], y[train], feat[train])
    m_naive = mape(y[test], naive.predict(X[test], feat[test]))
    m_ridge = mape(y[test], ridge.predict(X[test], feat[test]))
    m_gbm = mape(y[test], gbm.predict(X[test], feat[test]))
    assert m_gbm < m_naive
    assert abs(m_ridge - m_naive) < 1.0


def test_ensemble_weights_sum_to_one_and_blend():
    weights = inverse_mape_weights({"a": 5.0, "b": 10.0, "c": 20.0})
    assert abs(sum(weights.values()) - 1.0) < 1e-9
    assert weights["a"] > weights["b"] > weights["c"]
    X, y, feat, train, test = _train_test()
    models = [SeasonalNaive(), RidgeModel(), GradientBoostingModel()]
    ens = EnsembleModel(models, weights={
        "seasonal_naive": 0.2, "ridge": 0.4, "gradient_boosting": 0.4})
    ens.fit(X[train], y[train], feat[train])
    pred = ens.predict(X[test], feat[test])
    assert (pred > 0).all()
    assert len(pred) == int(test.sum())
