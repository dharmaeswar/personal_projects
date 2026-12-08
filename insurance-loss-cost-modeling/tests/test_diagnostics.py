import numpy as np
import pandas as pd
import pytest

from insurance_loss_cost import diagnostics


def test_rmse_and_mae_known_values():
    y_true = np.array([100.0, 200.0, 300.0])
    y_pred = np.array([110.0, 190.0, 310.0])
    assert diagnostics.rmse(y_true, y_pred) == pytest.approx(10.0)
    assert diagnostics.mae(y_true, y_pred) == pytest.approx(10.0)
    assert diagnostics.rmse(y_true, y_true) == 0.0


def test_gini_perfect_and_random():
    y_true = np.array([0.0, 0.0, 100.0, 300.0])
    assert diagnostics.gini_coefficient(y_true, y_true) == pytest.approx(1.0)
    rng = np.random.default_rng(0)
    # A random ranking carries no signal: normalized Gini near zero.
    random_preds = rng.random(400)
    random_true = rng.gamma(shape=2.0, scale=100.0, size=400)
    assert abs(diagnostics.gini_coefficient(random_true, random_preds)) < 0.15
    gini = diagnostics.gini_coefficient(y_true, np.array([1.0, 2.0, 3.0, 4.0]))
    assert 0.0 <= gini <= 1.0


def test_calibration_by_decile_sums():
    rng = np.random.default_rng(0)
    y_true = rng.gamma(shape=2.0, scale=100.0, size=500)
    y_pred = y_true * rng.normal(1.0, 0.1, size=500)
    table = diagnostics.calibration_by_decile(y_true, y_pred)
    assert len(table) == 10
    assert int(table["policies"].sum()) == 500
    assert table["ratio"].notna().all()


def test_lift_top_decile():
    y_true = np.array([10.0] * 90 + [100.0] * 10)
    y_pred = np.array([1.0] * 90 + [9.0] * 10)
    lift = diagnostics.lift_top_decile(y_true, y_pred)
    assert lift == pytest.approx(100.0 / 19.0, rel=0.05)
    assert diagnostics.lift_top_decile(np.zeros(5), np.ones(5)) == 0.0


def test_psi_identical_and_shifted():
    rng = np.random.default_rng(1)
    base = pd.Series(rng.normal(0, 1, 1000))
    assert diagnostics.population_stability_index(base, base) == pytest.approx(0.0, abs=0.01)
    shifted = pd.Series(rng.normal(2, 1, 1000))
    assert diagnostics.population_stability_index(base, shifted) > 0.20


def test_evaluate_model_bundle():
    y_true = np.array([50.0, 150.0, 250.0, 350.0])
    y_pred = np.array([60.0, 140.0, 260.0, 340.0])
    result = diagnostics.evaluate_model(y_true, y_pred)
    assert set(result) == {"rmse", "mae", "gini", "lift_top_decile"}
    assert result["rmse"] == pytest.approx(10.0)
