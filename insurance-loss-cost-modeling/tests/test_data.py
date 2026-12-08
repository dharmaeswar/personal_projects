import numpy as np
import pandas as pd
import pytest

from insurance_loss_cost import data as data_mod


def test_generate_is_deterministic():
    a = data_mod.generate_policies(n_policies=500, seed=7)
    b = data_mod.generate_policies(n_policies=500, seed=7)
    pd.testing.assert_frame_equal(a, b)


def test_generate_shape_and_columns():
    df = data_mod.generate_policies(n_policies=300, seed=42)
    assert len(df) == 300
    for col in ["policy_id", "policy_year", "territory", "driver_age_band",
                "vehicle_class", "prior_claims", "annual_mileage", "credit_tier",
                "exposure", "claim_count", "avg_severity", "loss_cost"]:
        assert col in df.columns


def test_values_are_sane():
    df = data_mod.generate_policies(n_policies=1000, seed=42)
    assert (df["claim_count"] >= 0).all()
    assert (df["exposure"] > 0).all() and (df["exposure"] <= 1.0).all()
    assert (df["loss_cost"] >= 0).all()
    assert (df["avg_severity"] >= 0).all()
    # Policies with no claims have zero severity and zero loss cost.
    assert (df.loc[df["claim_count"] == 0, "avg_severity"] == 0).all()
    assert (df.loc[df["claim_count"] == 0, "loss_cost"] == 0).all()
    # Some claims exist, and high-risk territory D costs more on average.
    assert df["claim_count"].sum() > 50
    assert df.groupby("territory")["loss_cost"].mean()["D"] > df.groupby("territory")["loss_cost"].mean()["A"]


def test_invalid_n_policies():
    with pytest.raises(ValueError):
        data_mod.generate_policies(n_policies=0)


def test_fingerprint_changes_with_data():
    a = data_mod.generate_policies(n_policies=200, seed=1)
    b = data_mod.generate_policies(n_policies=200, seed=2)
    assert data_mod.dataset_fingerprint(a) != data_mod.dataset_fingerprint(b)
    assert data_mod.dataset_fingerprint(a) == data_mod.dataset_fingerprint(a)
