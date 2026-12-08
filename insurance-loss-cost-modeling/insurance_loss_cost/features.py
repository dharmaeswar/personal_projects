"""Feature engineering for loss-cost modeling.

Turns raw policy rows into a model-ready design matrix: one-hot encoding
for the rating factors, log transforms for skewed numerics, a
prior-claims-by-territory interaction, and a policy-year train/test
split so the test set is always a later year than the training set
(no leakage from the future into the past).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CATEGORICAL = ["territory", "driver_age_band", "vehicle_class", "credit_tier"]
NUMERIC = ["prior_claims", "annual_mileage", "exposure"]
TARGET = "loss_cost"

FEATURE_COLUMNS: list[str] | None = None


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build the design matrix (no target column included)."""
    if df.empty:
        raise ValueError("input frame is empty")
    missing = [c for c in CATEGORICAL + NUMERIC if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns: {missing}")

    out = pd.DataFrame(index=df.index)
    out["log_mileage"] = np.log(df["annual_mileage"].clip(lower=1.0))
    out["prior_claims"] = df["prior_claims"].astype(float)
    out["exposure"] = df["exposure"].astype(float)
    out["mileage_per_exposure"] = df["annual_mileage"] / df["exposure"].clip(lower=0.01)
    # Interaction: repeat claimants in high-risk territories price worse.
    territory_risk = df["territory"].map({"A": 0, "B": 1, "C": 2, "D": 3}).astype(float)
    out["prior_x_territory"] = df["prior_claims"].astype(float) * territory_risk
    dummies = pd.get_dummies(df[CATEGORICAL], prefix=CATEGORICAL, dtype=float)
    out = pd.concat([out, dummies], axis=1)
    return out


def feature_columns(df: pd.DataFrame) -> list[str]:
    """Column names of the design matrix, in a fixed order."""
    return list(build_features(df).columns)


def align_features(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Rebuild features and align to a fixed column list (train columns).

    Missing dummy columns (a level unseen in this slice) become 0.0;
    extra columns are dropped. This is what keeps train and test
    matrices the same width.
    """
    feats = build_features(df)
    for col in columns:
        if col not in feats.columns:
            feats[col] = 0.0
    return feats[columns]


def split_by_year(df: pd.DataFrame, test_year: int = 2025) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Train on years before ``test_year``, test on ``test_year`` itself."""
    if "policy_year" not in df.columns:
        raise ValueError("missing policy_year column")
    train = df[df["policy_year"] < test_year].reset_index(drop=True)
    test = df[df["policy_year"] == test_year].reset_index(drop=True)
    if train.empty or test.empty:
        raise ValueError("split produced an empty train or test set")
    return train, test
