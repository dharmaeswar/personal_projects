"""Tests for the ML lifecycle module: feature pipeline, neural-network
model, experiment registry, scoring latency, and retraining signal."""

import numpy as np
import pandas as pd
import pytest

from fraud_validation.data import FEATURES, generate_transactions, train_test_split
from fraud_validation.ml_lifecycle import (
    ENGINEERED_FEATURES,
    ExperimentRegistry,
    NeuralNetModel,
    build_features,
    build_ml_lifecycle_section,
    evaluate_candidate,
    measure_scoring_latency,
    retraining_signal,
)
from fraud_validation.models import ChampionModel


@pytest.fixture(scope="module")
def raw():
    return generate_transactions(n=3000, seed=7)


@pytest.fixture(scope="module")
def featured(raw):
    return build_features(raw)


@pytest.fixture(scope="module")
def split(featured):
    return train_test_split(featured, test_size=0.25, seed=7)


def test_build_features_adds_all_engineered_columns(featured):
    for col in ENGINEERED_FEATURES:
        assert col in featured.columns


def test_build_features_no_missing_values(featured):
    assert not featured[ENGINEERED_FEATURES].isna().any().any()


def test_night_flag_matches_hour(raw, featured):
    expected = ((raw["hour"] < 5) | (raw["hour"] >= 23)).astype(int)
    pd.testing.assert_series_equal(
        featured["night_flag"].reset_index(drop=True),
        expected.reset_index(drop=True),
        check_names=False,
    )


def test_new_device_flag_matches_device_age(raw, featured):
    expected = (raw["device_age_days"] < 30).astype(int)
    pd.testing.assert_series_equal(
        featured["new_device_flag"].reset_index(drop=True),
        expected.reset_index(drop=True),
        check_names=False,
    )


def test_interaction_flag_is_product_of_inputs(raw, featured):
    expected = raw["cross_border"] * (1 - raw["card_present"])
    pd.testing.assert_series_equal(
        featured["cross_border_x_card_not_present"].reset_index(drop=True),
        expected.reset_index(drop=True),
        check_names=False,
    )


def test_velocity_ratio_is_bounded(featured):
    assert (featured["velocity_ratio_1h_24h"] >= 0).all()
    assert (featured["velocity_ratio_1h_24h"] <= featured["velocity_1h"] + 1).all()


def test_neural_net_scores_are_probabilities(split):
    train, test = split
    model = NeuralNetModel().fit(train)
    scores = model.predict(test)
    assert len(scores) == len(test)
    assert ((scores >= 0) & (scores <= 1)).all()


def test_neural_net_beats_chance(split):
    train, test = split
    result = evaluate_candidate(NeuralNetModel(), train, test)
    assert result["roc_auc"] > 0.6
    assert result["ks"] > 0.1
    assert result["n_train"] == len(train)
    assert result["n_test"] == len(test)


def test_registry_versions_runs_in_order(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.json")
    first = registry.log_run("fraud-mlp", {"hidden": (32, 16)}, {"roc_auc": 0.70})
    second = registry.log_run("fraud-mlp", {"hidden": (64, 32)}, {"roc_auc": 0.72})
    assert first["run_id"] == "fraud-mlp-v1"
    assert second["run_id"] == "fraud-mlp-v2"
    assert registry.best_run("fraud-mlp")["run_id"] == "fraud-mlp-v2"
    assert registry.best_run("no-such-model") is None


def test_registry_first_run_promotes_outright(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.json")
    run = registry.log_run("fraud-mlp", {}, {"roc_auc": 0.70})
    outcome = registry.promote(run["run_id"])
    assert outcome["promoted"] is True
    assert registry.production_run("fraud-mlp")["run_id"] == run["run_id"]


def test_registry_promotion_requires_margin(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.json")
    first = registry.log_run("fraud-mlp", {}, {"roc_auc": 0.72})
    registry.promote(first["run_id"])
    worse = registry.log_run("fraud-mlp", {}, {"roc_auc": 0.715})
    outcome = registry.promote(worse["run_id"])
    assert outcome["promoted"] is False
    assert "below" in outcome["reason"]
    assert registry.production_run("fraud-mlp")["run_id"] == first["run_id"]
    better = registry.log_run("fraud-mlp", {}, {"roc_auc": 0.75})
    outcome = registry.promote(better["run_id"])
    assert outcome["promoted"] is True
    assert registry.production_run("fraud-mlp")["run_id"] == better["run_id"]
    assert first["stage"] == "archived"


def test_registry_persists_across_instances(tmp_path):
    path = tmp_path / "experiments.json"
    registry = ExperimentRegistry(path)
    registry.log_run("fraud-mlp", {}, {"roc_auc": 0.71})
    reloaded = ExperimentRegistry(path)
    assert len(reloaded.runs) == 1
    assert reloaded.runs[0]["run_id"] == "fraud-mlp-v1"


def test_registry_promote_unknown_run(tmp_path):
    registry = ExperimentRegistry(tmp_path / "experiments.json")
    outcome = registry.promote("fraud-mlp-v99")
    assert outcome["promoted"] is False
    assert "not found" in outcome["reason"]


def test_scoring_latency_reports_positive_ms(split):
    train, test = split
    model = NeuralNetModel().fit(train)
    latency = measure_scoring_latency(model, test, n_repeats=2)
    assert latency["n_transactions"] == len(test)
    assert latency["ms_per_1000_transactions"] > 0
    assert latency["mean_seconds"] > 0


def test_retraining_signal_no_drift_on_same_distribution(raw):
    train, test = train_test_split(raw, test_size=0.25, seed=7)
    signal = retraining_signal(train, test, columns=FEATURES)
    assert signal["retrain"] is False
    assert signal["features_over_threshold"] == []


def test_retraining_signal_fires_on_shifted_amounts(raw):
    train, test = train_test_split(raw, test_size=0.25, seed=7)
    shifted = test.copy()
    shifted["amount"] = shifted["amount"] * 50
    signal = retraining_signal(train, shifted, columns=FEATURES)
    assert signal["retrain"] is True
    assert "amount" in signal["features_over_threshold"]


def test_lifecycle_report_section_contains_key_numbers(split, tmp_path):
    train, test = split
    champion_eval = evaluate_candidate(ChampionModel(), train, test)
    neural_eval = evaluate_candidate(NeuralNetModel(), train, test)
    registry = ExperimentRegistry(tmp_path / "experiments.json")
    run = registry.log_run(
        "fraud-scorer", {"hidden_layer_sizes": (16,)}, neural_eval
    )
    promotion = registry.promote(run["run_id"])
    latency = measure_scoring_latency(NeuralNetModel().fit(train), test, n_repeats=1)
    retraining = retraining_signal(train, test, columns=FEATURES)
    section = build_ml_lifecycle_section(
        champion_eval, neural_eval, registry, promotion, latency, retraining
    )
    assert "ML LIFECYCLE" in section
    assert "fraud-scorer-v1" in section
    assert "PROMOTED" in section
    assert f"{neural_eval['roc_auc']:.3f}" in section
