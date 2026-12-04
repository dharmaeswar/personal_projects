import numpy as np
import pytest

from finetune.data import generate_episodes, horizon_bucket, split_by_episode


def test_generate_shapes():
    X, y, ep, step = generate_episodes(10, horizon=8, seed=0)
    assert X.shape == (80, 6)
    assert y.shape == (80,)
    assert set(np.unique(y)) <= {0, 1}
    assert step.max() == 7 and step.min() == 0


def test_generate_deterministic():
    a = generate_episodes(20, seed=3)
    b = generate_episodes(20, seed=3)
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])
    c = generate_episodes(20, seed=4)
    assert not np.array_equal(a[0], c[0])


def test_base_task_signal_is_noise():
    # In the base task the early-decision signal (feature 1) must not predict y.
    X, y, _, _ = generate_episodes(300, seed=0, task="base")
    corr = np.corrcoef(X[:, 1], y)[0, 1]
    assert abs(corr) < 0.15


def test_target_task_signal_predicts_late_labels():
    X, y, _, step = generate_episodes(300, seed=0, task="target")
    late = step >= 6
    corr_late = np.corrcoef(X[late, 1], y[late])[0, 1]
    early = step <= 1
    corr_early = np.corrcoef(X[early, 1], y[early])[0, 1]
    assert corr_late > corr_early + 0.1


def test_split_by_episode_no_leakage():
    X, y, ep, step = generate_episodes(50, seed=0)
    parts = split_by_episode(X, y, ep, step, seed=0)
    train_eps = set(parts["train"][2].tolist())
    val_eps = set(parts["val"][2].tolist())
    test_eps = set(parts["test"][2].tolist())
    assert not (train_eps & val_eps)
    assert not (train_eps & test_eps)
    assert not (val_eps & test_eps)
    assert len(train_eps) + len(val_eps) + len(test_eps) == 50


def test_horizon_bucket():
    buckets = horizon_bucket(np.array([0, 3, 4, 7]))
    assert list(buckets) == ["short", "short", "long", "long"]


def test_invalid_task():
    with pytest.raises(ValueError):
        generate_episodes(5, task="other")
