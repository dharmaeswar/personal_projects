import math
import random

import pytest

from model_validation_toolkit.risk_models import (
    benchmark_comparison,
    historical_var_es,
    kupiec_backtest,
    parametric_var_es,
    risk_model_review,
    stress_sensitivity,
)


def losses(n=500, seed=7, sigma=1.0):
    rng = random.Random(seed)
    return [rng.gauss(0.0, sigma) for _ in range(n)]


def test_historical_var_es_ordering():
    r = historical_var_es(losses(), 0.99)
    assert r["expected_shortfall"] >= r["var"] > 0
    assert r["tail_observations"] >= 1


def test_higher_confidence_higher_var():
    data = losses()
    assert historical_var_es(data, 0.99)["var"] > historical_var_es(data, 0.95)["var"]


def test_parametric_close_to_historical_for_normal():
    data = losses(n=4000)
    h = historical_var_es(data, 0.99)["var"]
    p = parametric_var_es(data, 0.99)["var"]
    assert abs(h / p - 1.0) < 0.15


def test_kupiec_pass_at_expected_rate():
    r = kupiec_backtest(5, 500, 0.99)
    assert r["pass_5pct"] and r["observed_rate"] == pytest.approx(0.01)


def test_kupiec_fail_when_far_too_many_exceedances():
    r = kupiec_backtest(40, 500, 0.99)
    assert not r["pass_5pct"]


def test_kupiec_zero_exceedances():
    r = kupiec_backtest(0, 250, 0.99)
    assert r["lr_statistic"] >= 0


def test_stress_scales_var():
    rows = stress_sensitivity(losses(), shocks=(1.0, 2.0))
    assert rows[1]["var"] == pytest.approx(2.0 * rows[0]["var"])
    assert rows[1]["var_change_pct"] == pytest.approx(100.0)


def test_benchmark_flags_divergence():
    data = losses()
    bench = historical_var_es(data, 0.99)["var"]
    assert benchmark_comparison(data, bench)["within_tolerance"]
    assert not benchmark_comparison(data, bench * 2)["within_tolerance"]


def test_review_summary_shape():
    data = losses()
    var_series = [historical_var_es(data, 0.99)["var"]] * len(data)
    r = risk_model_review(data, var_series)
    assert set(r) == {"backtest", "benchmark", "stress", "es_ge_var"}
    assert r["es_ge_var"]


def test_short_series_rejected():
    with pytest.raises(ValueError):
        historical_var_es([1.0, 2.0])


def test_misaligned_review_rejected():
    with pytest.raises(ValueError):
        risk_model_review(losses(100), [1.0] * 50)
