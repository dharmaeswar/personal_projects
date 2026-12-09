"""Tests for the database-to-deployment pipeline (model_deploy)."""

import numpy as np
import pytest

from clinical_agent.model_deploy import (
    FEATURE_NAMES,
    GATE,
    build_dataset,
    build_monthly_utilization,
    deployment_gate,
    forecast_utilization,
    model_card,
    monitoring_dashboard_spec,
    run_deployment_pipeline,
    sql_feature_extract,
    train_models,
)


def test_dataset_is_deterministic():
    first = build_dataset()
    second = build_dataset()
    for a, b in zip(first[:3], second[:3]):
        np.testing.assert_array_equal(a, b)


def test_dataset_shapes_and_ids_are_opaque():
    X, y_reg, y_clf, ids = build_dataset(n=400)
    assert X.shape == (400, 6)
    assert len(y_reg) == 400
    assert len(y_clf) == 400
    assert set(y_clf) <= {0, 1}
    assert all(pid.startswith("PAT-") for pid in ids)
    assert all(len(pid) == 8 for pid in ids)


def test_sql_extract_names_the_feature_columns():
    sql = sql_feature_extract()
    for column in (
        "comorbidity_count",
        "prior_visits_12m",
        "lab_abnormal_count",
        "medication_count",
        "days_since_last_visit",
        "length_of_stay_days",
        "readmitted_30d",
    ):
        assert column in sql
    assert "FROM patients" in sql


def test_models_cover_regression_and_three_classifiers():
    X, y_reg, y_clf, _ = build_dataset()
    results = train_models(X, y_reg, y_clf)
    assert set(results) == {
        "linear_regression_length_of_stay",
        "random_forest_readmission",
        "svm_readmission",
        "naive_bayes_readmission",
    }
    assert results["linear_regression_length_of_stay"]["task"] == "regression"
    assert results["linear_regression_length_of_stay"]["n_test"] == 100
    for name in (
        "random_forest_readmission",
        "svm_readmission",
        "naive_bayes_readmission",
    ):
        assert results[name]["task"] == "classification"
        assert 0.0 <= results[name]["accuracy"] <= 1.0
        assert 0.0 <= results[name]["f1"] <= 1.0


def test_regression_metrics_are_sane():
    X, y_reg, y_clf, _ = build_dataset()
    reg = train_models(X, y_reg, y_clf)["linear_regression_length_of_stay"]
    assert 0.0 < reg["r2"] < 1.0
    assert 0.0 < reg["mae_days"] < 5.0


def test_time_series_forecast_has_holdout_and_horizon():
    counts = build_monthly_utilization(months=24)
    assert len(counts) == 24
    result = forecast_utilization(counts, horizon=3, holdout=6)
    assert len(result["forecast_next_months"]) == 3
    assert len(result["holdout_actual"]) == 6
    assert len(result["holdout_predicted"]) == 6
    assert 0.0 <= result["mape"] < 1.0
    assert result["trend_per_month"] > 0  # seeded upward trend


def test_gate_deploys_when_all_metrics_clear():
    good_models = {
        "linear_regression_length_of_stay": {
            "r2": 0.50,
            "mae_days": 1.0,
        },
        "random_forest_readmission": {"accuracy": 0.80, "f1": 0.70},
        "svm_readmission": {"accuracy": 0.78, "f1": 0.68},
        "naive_bayes_readmission": {"accuracy": 0.75, "f1": 0.65},
    }
    gate = deployment_gate(good_models, {"mape": 0.05})
    assert gate["verdict"] == "DEPLOY"
    assert gate["reasons"] == []


def test_gate_holds_and_names_each_failing_metric():
    bad_models = {
        "linear_regression_length_of_stay": {
            "r2": 0.10,
            "mae_days": 3.5,
        },
        "random_forest_readmission": {"accuracy": 0.60, "f1": 0.50},
        "svm_readmission": {"accuracy": 0.80, "f1": 0.70},
        "naive_bayes_readmission": {"accuracy": 0.80, "f1": 0.70},
    }
    gate = deployment_gate(bad_models, {"mape": 0.30})
    assert gate["verdict"] == "HOLD"
    assert len(gate["reasons"]) == 5  # r2, mae, rf accuracy, rf f1, mape
    assert any("R2" in r for r in gate["reasons"])
    assert any("MAPE" in r for r in gate["reasons"])


def test_gate_thresholds_match_documented_gate():
    assert GATE["regression_r2_min"] == 0.30
    assert GATE["classifier_accuracy_min"] == 0.70
    assert GATE["timeseries_mape_max"] == 0.15


def test_dashboard_spec_covers_accuracy_mae_drift_and_forecast():
    spec = monitoring_dashboard_spec()
    assert spec["tool"] == "Tableau / Microsoft Fabric"
    titles = [p["title"] for p in spec["panels"]]
    assert len(titles) == 4
    assert any("accuracy" in t for t in titles)
    assert any("MAE" in t for t in titles)
    assert any("drift" in t for t in titles)
    assert any("forecast" in t for t in titles)


def test_model_card_states_synthetic_data_and_xgboost_gap():
    card = run_deployment_pipeline()
    assert card["data"]["synthetic"] is True
    assert card["data"]["features"] == FEATURE_NAMES
    assert card["data"]["rows"] == 400
    assert card["gate"]["verdict"] in ("DEPLOY", "HOLD")
    candidates = card["candidates_not_trained"]
    assert len(candidates) == 1
    assert candidates[0]["model"] == "XGBoost"
    assert "not installed" in candidates[0]["reason"]


def test_full_pipeline_is_reproducible():
    first = run_deployment_pipeline()
    second = run_deployment_pipeline()
    assert first == second
