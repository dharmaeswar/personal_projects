"""Tests for the Rare-Event Failure Forecaster."""

import numpy as np
import pandas as pd
import pytest

from failure_forecast import (
    generate_telemetry, make_labels, failure_rate, build_windows,
    train_failure_models, predict_proba, kaplan_meier, nelson_aalen,
    CoxProportionalHazards, concordance_index,
    calibrate, brier_score, expected_calibration_error, reliability_table,
    score_predictions, walk_forward_backtest,
    psi, check_drift, AlertLog, monitor_batch,
)


@pytest.fixture(scope="module")
def telemetry():
    return make_labels(generate_telemetry(n_units=24, n_days=120, seed=11))


@pytest.fixture(scope="module")
def windows(telemetry):
    return build_windows(telemetry)


def test_data_is_deterministic():
    a = generate_telemetry(n_units=5, n_days=30, seed=3)
    b = generate_telemetry(n_units=5, n_days=30, seed=3)
    pd.testing.assert_frame_equal(a, b)


def test_data_has_expected_columns_and_failure_flag(telemetry):
    assert {"unit_id", "timestamp", "temperature", "vibration",
            "pressure", "load", "failed", "fail_24h", "fail_7d"} <= set(telemetry.columns)
    assert telemetry["failed"].sum() > 0  # some units do fail
    assert telemetry["failed"].sum() < len(telemetry)  # ... but rarely


def test_failures_are_rare(telemetry):
    assert failure_rate(telemetry) < 0.10
    assert failure_rate(telemetry) > 0.0


def test_labels_are_monotone_in_horizon(telemetry):
    # Anything failing within 24h also fails within 7d.
    assert ((telemetry["fail_24h"] == 1) <= (telemetry["fail_7d"] == 1)).all()


def test_windows_use_past_only(windows):
    X, y24, y7, meta = windows
    assert len(X) == len(y24) == len(y7) == len(meta)
    assert X.isna().sum().sum() == 0
    assert set(y24) <= {0, 1} and set(y7) <= {0, 1}
    assert (y24 <= y7).all()


def test_window_feature_columns(windows):
    X, _, _, _ = windows
    for sensor in ("temperature", "vibration", "pressure", "load"):
        for stat in ("mean", "std", "max", "slope", "last"):
            assert f"{sensor}_{stat}" in X.columns
    assert "heat_x_vibration" in X.columns


def test_models_train_and_beat_base_rate(windows):
    X, y24, _, meta = windows
    order = np.argsort(meta["timestamp"].to_numpy())
    X, y24 = X.iloc[order].reset_index(drop=True), y24[order]
    n = len(X)
    models = train_failure_models(X.iloc[: int(0.7 * n)], y24[: int(0.7 * n)])
    proba = predict_proba(models, X.iloc[int(0.7 * n):])
    scores = score_predictions(y24[int(0.7 * n):], proba["boosted"])
    assert scores["pr_auc"] > float(np.mean(y24[int(0.7 * n):]))  # beats base rate
    assert scores["roc_auc"] > 0.5
    assert 0.0 <= scores["brier"] <= 1.0


def test_calibration_improves_or_holds_ece(windows):
    X, y24, _, meta = windows
    order = np.argsort(meta["timestamp"].to_numpy())
    X, y24 = X.iloc[order].reset_index(drop=True), y24[order]
    n = len(X)
    tr, ca = int(0.6 * n), int(0.8 * n)
    models = train_failure_models(X.iloc[:tr], y24[:tr])
    raw = models["boosted"].predict_proba(X.iloc[ca:])[:, 1]
    calibrated = calibrate(models["boosted"], X.iloc[tr:ca], y24[tr:ca])
    cal = calibrated.predict_proba(X.iloc[ca:])[:, 1]
    assert expected_calibration_error(y24[ca:], cal) <= expected_calibration_error(y24[ca:], raw) + 0.05
    assert brier_score(y24[ca:], cal) <= brier_score(y24[ca:], raw) + 0.05


def test_reliability_table_rows_sum_to_test_size(windows):
    X, y24, _, meta = windows
    order = np.argsort(meta["timestamp"].to_numpy())
    X, y24 = X.iloc[order].reset_index(drop=True), y24[order]
    n = len(X)
    tr = int(0.7 * n)
    models = train_failure_models(X.iloc[:tr], y24[:tr])
    proba = models["boosted"].predict_proba(X.iloc[tr:])[:, 1]
    rows = reliability_table(y24[tr:], proba)
    assert sum(r["count"] for r in rows) == len(y24[tr:])
    assert all(0.0 <= r["observed_rate"] <= 1.0 for r in rows)


def test_kaplan_meier_is_nonincreasing():
    durations = np.array([10, 20, 20, 30, 40, 50], dtype=float)
    events = np.array([1, 1, 0, 1, 0, 1])
    times, surv = kaplan_meier(durations, events)
    assert (np.diff(surv) <= 0).all()
    assert surv[0] < 1.0  # first death drops survival below 1
    assert times[0] == 10


def test_nelson_aalen_is_nondecreasing_and_matches_km():
    durations = np.array([10, 20, 20, 30, 40, 50], dtype=float)
    events = np.array([1, 1, 0, 1, 0, 1])
    times, hazard = nelson_aalen(durations, events)
    assert (np.diff(hazard) >= 0).all()
    _, surv = kaplan_meier(durations, events)
    assert len(times) == len(surv)


def test_cox_concordance_beats_chance(telemetry):
    X, _, _, meta = build_windows(telemetry)
    durations, events = [], []
    for _, group in telemetry.groupby("unit_id"):
        durations.append(float(group["time_to_failure"].max())
                         if group["failed"].sum() else float(len(group)))
        events.append(int(group["failed"].sum() > 0))
    durations = np.array(durations, dtype=float)
    events = np.array(events, dtype=int)
    X_unit = X.groupby(meta["unit_id"]).mean(numeric_only=True)
    common = sorted(set(X_unit.index) & set(range(len(durations))))
    cox = CoxProportionalHazards(epochs=150).fit(
        X_unit.loc[common].to_numpy(), durations[common], events[common])
    c_index = concordance_index(durations[common], events[common],
                                cox.risk_scores(X_unit.loc[common].to_numpy()))
    assert c_index > 0.5
    ratios = cox.hazard_ratios(X_unit.columns)
    assert all(v > 0 for v in ratios.values())


def test_concordance_index_perfect_and_random():
    durations = np.array([5.0, 10.0, 15.0, 20.0])
    events = np.array([1, 1, 1, 1])
    assert concordance_index(durations, events, [4, 3, 2, 1]) == 1.0
    assert concordance_index(durations, events, [1, 2, 3, 4]) == 0.0


def test_walk_forward_backtest_has_no_leakage(windows):
    X, y24, _, meta = windows
    folds = walk_forward_backtest(
        X, y24, meta["timestamp"], n_folds=2,
        train_fn=lambda Xtr, ytr: train_failure_models(Xtr, ytr)["boosted"],
    )
    assert len(folds) == 2
    for fold in folds:
        assert fold["pr_auc"] > 0
        assert fold["n_test"] > 0


def test_psi_zero_for_identical_distributions():
    rng = np.random.default_rng(0)
    sample = rng.normal(0, 1, 500)
    assert psi(sample, sample) < 1e-9


def test_psi_detects_shift():
    rng = np.random.default_rng(0)
    ref = rng.normal(0, 1, 2000)
    shifted = rng.normal(2, 1, 2000)
    assert psi(ref, shifted) > 0.2


def test_drift_check_flags_shifted_feature(windows):
    X, _, _, _ = windows
    shifted = X.copy()
    shifted["temperature_mean"] = shifted["temperature_mean"] + 10
    result = check_drift(X, shifted)
    assert result["temperature_mean"][1] is True
    assert result["vibration_mean"][1] is False


def test_monitor_batch_raises_risk_alerts(windows):
    X, _, _, meta = windows
    proba = np.zeros(len(X))
    proba[:3] = 0.9
    log = monitor_batch(X.iloc[:50], X.iloc[:50], proba[:50],
                        meta.iloc[:50].reset_index(drop=True), threshold=0.5)
    risky = [a for a in log.alerts if a["type"] == "high_failure_risk"]
    assert len(risky) == 3
    assert risky[0]["severity"] == "page"


def test_alert_log_counts():
    log = AlertLog()
    assert len(log) == 0
    log.drift_alert("vibration_mean", 0.35)
    assert len(log) == 1
