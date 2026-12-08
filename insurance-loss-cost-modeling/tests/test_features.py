import numpy as np
import pandas as pd
import pytest

from insurance_loss_cost import data as data_mod
from insurance_loss_cost import features


@pytest.fixture(scope="module")
def frame():
    return data_mod.generate_policies(n_policies=800, seed=42)


def test_build_features_no_nan(frame):
    feats = features.build_features(frame)
    assert feats.isna().sum().sum() == 0
    assert len(feats) == len(frame)


def test_build_features_has_expected_columns(frame):
    feats = features.build_features(frame)
    assert "log_mileage" in feats.columns
    assert "prior_x_territory" in feats.columns
    assert any(c.startswith("territory_") for c in feats.columns)
    assert any(c.startswith("credit_tier_") for c in feats.columns)


def test_build_features_rejects_empty():
    with pytest.raises(ValueError):
        features.build_features(pd.DataFrame())


def test_align_features_fills_missing_levels(frame):
    cols = features.feature_columns(frame)
    # A slice with only one territory still aligns to full width.
    sliced = frame[frame["territory"] == "A"].reset_index(drop=True)
    aligned = features.align_features(sliced, cols)
    assert list(aligned.columns) == cols
    assert aligned.shape[1] == len(cols)
    assert aligned.isna().sum().sum() == 0


def test_split_by_year_no_leakage(frame):
    train, test = features.split_by_year(frame, test_year=2025)
    assert (train["policy_year"] < 2025).all()
    assert (test["policy_year"] == 2025).all()
    assert len(train) > 0 and len(test) > 0
    assert len(train) + len(test) == len(frame)


def test_split_rejects_missing_year_column(frame):
    with pytest.raises(ValueError):
        features.split_by_year(frame.drop(columns=["policy_year"]))
