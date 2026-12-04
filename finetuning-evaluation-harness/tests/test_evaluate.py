import numpy as np

from finetune.data import generate_episodes, split_by_episode
from finetune.evaluate import accuracy, bootstrap_ci, evaluate, mcnemar_exact


def test_accuracy():
    assert accuracy([0, 1, 1], [0, 1, 0]) == 2 / 3


def test_bootstrap_ci_contains_point_estimate():
    rng = np.random.default_rng(0)
    correct = (rng.random(200) < 0.8).astype(float)
    lo, hi = bootstrap_ci(correct, n_resamples=200, seed=0)
    assert lo <= float(np.mean(correct)) <= hi
    assert 0 <= lo < hi <= 1


def test_mcnemar_identical_predictions():
    y = np.array([0, 1, 1, 0])
    assert mcnemar_exact(y, y, y) == 1.0


def test_mcnemar_clear_improvement_is_significant():
    # B fixes 10 cases A got wrong and breaks none: strongly significant.
    y = np.array([1] * 20)
    a = np.array([0] * 10 + [1] * 10)
    b = np.array([1] * 20)
    assert mcnemar_exact(y, a, b) < 0.01


def test_evaluate_report_shape():
    from finetune.model import LogisticModel

    X, y, ep, step = generate_episodes(40, seed=0, task="target")
    m = LogisticModel(6, seed=0)
    for _ in range(30):
        m.gradient_step(X, y, lr=0.3)
    rep = evaluate(m, X, y, step, n_resamples=100, seed=0)
    assert rep["n"] == 320
    assert 0 <= rep["accuracy"] <= 1
    assert set(rep["slices"]) == {"short", "long"}
    assert rep["ci_95"][0] <= rep["accuracy"] <= rep["ci_95"][1]
