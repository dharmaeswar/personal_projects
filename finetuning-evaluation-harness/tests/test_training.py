import os

import numpy as np

from finetune.data import generate_episodes, split_by_episode
from finetune.evaluate import evaluate
from finetune.training import finetune, train_base


def _target_split(seed=0):
    X, y, ep, step = generate_episodes(120, seed=seed, task="target")
    return split_by_episode(X, y, ep, step, seed=seed)


def test_base_model_ignores_early_signal():
    X, y, ep, step = generate_episodes(200, seed=0, task="base")
    parts = split_by_episode(X, y, ep, step, seed=0)
    model, _ = train_base(*parts["train"][:2], *parts["val"][:2], seed=0)
    # The base task never rewards the early-decision signal, so its weight
    # stays far below the immediate-cue weight: the model leans on the cue.
    assert abs(model.weights[1]) < abs(model.weights[0]) / 5


def test_finetune_improves_long_horizon_accuracy(tmp_path):
    Xb, yb, eb, sb = generate_episodes(200, seed=0, task="base")
    base_parts = split_by_episode(Xb, yb, eb, sb, seed=0)
    base_model, _ = train_base(*base_parts["train"][:2], *base_parts["val"][:2], seed=0)
    base_weights_before = base_model.weights.copy()
    tgt = _target_split(seed=1)
    tuned, _ = finetune(
        base_model, *tgt["train"][:2], *tgt["val"][:2],
        checkpoint_dir=str(tmp_path),
    )
    # The base model itself must not change during fine-tuning.
    assert np.allclose(base_model.weights, base_weights_before)
    X_test, y_test, _, step_test = tgt["test"]
    base_eval = evaluate(base_model, X_test, y_test, step_test, n_resamples=100, seed=0)
    tuned_eval = evaluate(tuned, X_test, y_test, step_test, n_resamples=100, seed=0)
    assert tuned_eval["slices"]["long"] > base_eval["slices"]["long"] + 0.05
    assert tuned_eval["accuracy"] > base_eval["accuracy"]
    assert os.path.exists(os.path.join(str(tmp_path), "epoch-001.json"))


def test_finetune_learns_early_signal_weight():
    Xb, yb, eb, sb = generate_episodes(200, seed=0, task="base")
    base_parts = split_by_episode(Xb, yb, eb, sb, seed=0)
    base_model, _ = train_base(*base_parts["train"][:2], *base_parts["val"][:2], seed=0)
    tgt = _target_split(seed=1)
    tuned, _ = finetune(base_model, *tgt["train"][:2], *tgt["val"][:2])
    assert tuned.weights[1] > base_model.weights[1] + 0.3
