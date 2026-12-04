from finetune.gates import regression_gate
from finetune.oversight import oversight_report, sample_for_review, wilson_ci


def _report(acc, short, long):
    return {"accuracy": acc, "slices": {"short": short, "long": long}}


def test_gate_ships_on_gain_without_regression():
    gate = regression_gate(_report(0.70, 0.75, 0.65), _report(0.85, 0.80, 0.90))
    assert gate["decision"] == "SHIP"
    assert gate["reasons"] == []


def test_gate_holds_on_small_gain():
    gate = regression_gate(_report(0.70, 0.75, 0.65), _report(0.71, 0.76, 0.66))
    assert gate["decision"] == "HOLD"


def test_gate_holds_on_slice_regression():
    gate = regression_gate(_report(0.70, 0.75, 0.65), _report(0.85, 0.70, 0.95))
    assert gate["decision"] == "HOLD"
    assert any("short" in r for r in gate["reasons"])


def test_wilson_ci_bounds():
    lo, hi = wilson_ci(5, 100)
    assert 0 <= lo < 0.05 < hi <= 1
    lo0, hi0 = wilson_ci(0, 0)
    assert (lo0, hi0) == (0.0, 1.0)


def test_sample_for_review_size_and_deterministic():
    idx = sample_for_review(100, rate=0.2, seed=0)
    assert len(idx) == 20
    assert list(idx) == list(sample_for_review(100, rate=0.2, seed=0))


def test_oversight_report_fields():
    import numpy as np

    rng = np.random.default_rng(0)
    y_true = rng.integers(0, 2, size=200)
    y_pred = y_true.copy()
    y_pred[:20] = 1 - y_pred[:20]
    rep = oversight_report(y_true, y_pred, rate=0.2, seed=0)
    assert rep["reviewed"] == 40
    assert rep["total"] == 200
    assert rep["true_error_rate"] == 0.1
    assert rep["review_burden_saved"] == 0.8
    lo, hi = rep["error_rate_ci_95"]
    assert 0 <= lo <= hi <= 1
