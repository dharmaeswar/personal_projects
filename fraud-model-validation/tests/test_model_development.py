"""Tests for predictive-model development: optimization, assumption reliability, comparison."""

import numpy as np
import pytest

from fraud_validation.data import FEATURES, generate_transactions, train_test_split
from fraud_validation.metrics import evaluate_model
from fraud_validation.model_development import (
    assumption_reliability,
    build_model_development_section,
    compare_approaches,
    fit_challenger,
    optimize_challenger,
)
from fraud_validation.models import ChampionModel


@pytest.fixture(scope="module")
def splits():
    data = generate_transactions(n=4000)
    train, test = train_test_split(data)
    fit, val = train_test_split(train, test_size=0.25)
    return train, test, fit, val


def test_optimize_challenger_runs_full_grid(splits):
    _, _, fit, val = splits
    result = optimize_challenger(fit, val)
    assert result["n_trials"] == 8
    assert len(result["trials"]) == 8
    assert result["best_roc_auc"] == max(t["roc_auc"] for t in result["trials"])
    assert 0.5 < result["best_roc_auc"] <= 1.0
    assert set(result["best_params"]) == {"n_estimators", "learning_rate", "max_depth"}


def test_optimize_challenger_best_params_are_from_grid(splits):
    _, _, fit, val = splits
    result = optimize_challenger(fit, val)
    assert result["best_params"]["n_estimators"] in (100, 150)
    assert result["best_params"]["learning_rate"] in (0.05, 0.08)
    assert result["best_params"]["max_depth"] in (2, 3)


def test_fit_challenger_predicts_probabilities(splits):
    train, test, _, _ = splits
    model = fit_challenger(
        {"n_estimators": 100, "learning_rate": 0.05, "max_depth": 2}, train
    )
    scores = model.predict_proba(test[FEATURES].to_numpy(dtype=float))[:, 1]
    assert len(scores) == len(test)
    assert np.all((scores >= 0) & (scores <= 1))


def test_assumption_reliability_shape(splits):
    train, test, _, _ = splits
    champion = ChampionModel().fit(train)
    y_true = test["is_fraud"].to_numpy()
    result = assumption_reliability(
        y_true, champion.predict(test), test, champion, train
    )
    assert 0.0 <= result["calibration_gap"] <= 1.0
    assert isinstance(result["decile_inversions"], int)
    assert isinstance(result["top_decile_inversion"], bool)
    assert isinstance(result["escalate"], bool)
    assert len(result["sensitivity"]) == len(FEATURES)
    assert result["most_sensitive_feature"] in FEATURES
    assert result["findings"]


def test_assumption_sensitivity_sorted_descending(splits):
    train, test, _, _ = splits
    champion = ChampionModel().fit(train)
    result = assumption_reliability(
        test["is_fraud"].to_numpy(), champion.predict(test), test, champion, train
    )
    changes = [s["mean_abs_score_change"] for s in result["sensitivity"]]
    assert changes == sorted(changes, reverse=True)
    assert all(c >= 0 for c in changes)


def test_compare_approaches_picks_highest_auc(splits):
    train, test, _, _ = splits
    champion = ChampionModel().fit(train)
    y_true = test["is_fraud"].to_numpy()
    results = {
        name: evaluate_model(y_true, score)
        for name, score in {
            "champion": champion.predict(test),
            "benchmark": np.full(len(test), float(y_true.mean())),
        }.items()
    }
    optimized = evaluate_model(y_true, champion.predict(test))
    comparison = compare_approaches(results, optimized)
    assert len(comparison["rows"]) == 3
    aucs = [r["roc_auc"] for r in comparison["rows"]]
    assert aucs == sorted(aucs, reverse=True)
    assert comparison["best_approach"].startswith(comparison["rows"][0]["approach"][:10])
    assert comparison["recommendation"]


def test_compare_approaches_flags_big_challenger_gain():
    results = {
        "champion": {"roc_auc": 0.70, "ks": 0.30},
        "benchmark": {"roc_auc": 0.50, "ks": 0.0},
    }
    comparison = compare_approaches(results, {"roc_auc": 0.85, "ks": 0.55})
    assert "challenger-promotion review" in comparison["recommendation"]
    assert comparison["best_approach"].startswith("challenger")


def test_build_section_contains_decision(splits):
    train, test, fit, val = splits
    champion = ChampionModel().fit(train)
    y_true = test["is_fraud"].to_numpy()
    optimization = optimize_challenger(fit, val)
    assumptions = assumption_reliability(
        y_true, champion.predict(test), test, champion, train
    )
    results = {
        "champion": evaluate_model(y_true, champion.predict(test)),
        "benchmark": evaluate_model(y_true, np.full(len(test), float(y_true.mean()))),
    }
    comparison = compare_approaches(
        results, evaluate_model(y_true, champion.predict(test))
    )
    section = build_model_development_section(optimization, assumptions, comparison)
    assert "MODEL DEVELOPMENT" in section
    assert "Challenger optimization" in section
    assert "Assumption reliability" in section
    assert "Recommendation:" in section
    assert str(optimization["best_params"]["n_estimators"]) in section
