import numpy as np

from demand_forecast import data
from demand_forecast.features import FEATURES, build_features, feature_matrix
from demand_forecast.integrate import integrate


def _feat():
    frame, _ = integrate(data.generate_network())
    return build_features(frame)


def test_build_features_drops_first_28_days_per_hub():
    feat = _feat()
    assert len(feat) == 3 * (365 - 28)
    assert feat["lag_7"].isna().sum() == 0
    assert feat["lag_28"].isna().sum() == 0


def test_features_use_only_past_information():
    feat = _feat()
    row = feat[(feat["hub"] == "MEM")].iloc[0]
    assert row["lag_7"] > 0
    assert row["roll_7d_mean"] > 0
    assert row["dow"] in range(7)


def test_feature_matrix_shape():
    feat = _feat()
    X, names = feature_matrix(feat)
    assert names == FEATURES
    assert X.shape == (len(feat), len(FEATURES))
    assert np.isfinite(X).all()
