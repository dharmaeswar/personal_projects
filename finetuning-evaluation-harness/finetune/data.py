"""Synthetic long-horizon task data.

Every row is one step of a multi-step episode. The label (correct action)
depends on an immediate cue and on an early-decision signal whose influence
grows with the step index: decisions made early have consequences much later.
That is the point of the task — a model trained only on short-horizon data
never sees the early-decision signal matter, so it must be fine-tuned on
long-horizon episodes to learn it.

All data is synthetic and seeded. No external calls, no real model outputs.
"""

import numpy as np

N_FEATURES = 6
# Feature order: [immediate cue, early-decision signal, noise, noise, noise, step index]


def _logit(f0, f1, step, horizon, task):
    """Linear log-odds for the correct action."""
    w_early = 0.0 if task == "base" else 0.5 + 0.4 * step
    return 1.5 * f0 + w_early * f1 + 0.3 * (step / max(horizon - 1, 1)) - 1.2


def generate_episodes(n_episodes, horizon=8, seed=0, task="target"):
    """Generate episodes. Returns (X, y, episode_id, step).

    task="base": the early-decision signal is random noise uncorrelated with
    the label (short-horizon task — the signal never matters).
    task="target": the early-decision signal is fixed per episode and its
    weight grows with the step (long-horizon task).
    """
    if task not in ("base", "target"):
        raise ValueError("task must be 'base' or 'target'")
    if n_episodes <= 0 or horizon < 2:
        raise ValueError("need n_episodes > 0 and horizon >= 2")
    rng = np.random.default_rng(seed)
    plans = rng.integers(0, 2, size=n_episodes)
    n = n_episodes * horizon
    X = np.zeros((n, N_FEATURES))
    y = np.zeros(n, dtype=int)
    episode_id = np.zeros(n, dtype=int)
    step = np.zeros(n, dtype=int)
    row = 0
    for ep in range(n_episodes):
        plan = plans[ep]
        for t in range(horizon):
            f0 = rng.integers(0, 2)
            if task == "base":
                f1 = rng.integers(0, 2)
            else:
                f1 = plan
            noise = rng.normal(0, 1, size=3)
            eps = rng.normal(0, 0.3)
            logit = _logit(f0, f1, t, horizon, task) + eps
            X[row] = [f0, f1, noise[0], noise[1], noise[2], t / (horizon - 1)]
            y[row] = 1 if logit > 0 else 0
            episode_id[row] = ep
            step[row] = t
            row += 1
    return X, y, episode_id, step


def split_by_episode(X, y, episode_id, step, train_frac=0.6, val_frac=0.2, seed=0):
    """Split by episode id so no episode appears in two splits."""
    rng = np.random.default_rng(seed)
    eps = np.unique(episode_id)
    rng.shuffle(eps)
    n_train = int(len(eps) * train_frac)
    n_val = int(len(eps) * val_frac)
    train_eps = set(eps[:n_train].tolist())
    val_eps = set(eps[n_train:n_train + n_val].tolist())
    out = {}
    for name, wanted in (("train", train_eps), ("val", val_eps)):
        mask = np.array([e in wanted for e in episode_id])
        out[name] = (X[mask], y[mask], episode_id[mask], step[mask])
    mask = np.array([e not in train_eps and e not in val_eps for e in episode_id])
    out["test"] = (X[mask], y[mask], episode_id[mask], step[mask])
    return out


def horizon_bucket(step, horizon=8):
    """'short' for the first half of an episode, 'long' for the second half."""
    return np.where(step < horizon // 2, "short", "long")
