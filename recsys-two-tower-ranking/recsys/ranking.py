"""Ranking model over retrieved candidates.

A logistic-regression ranker trained with full-batch gradient descent
and a manual Adam update (same approach as the retrieval model).
Features are computed from the retrieval model's embeddings plus
behavioural signals, all available at serving time:

* ``dot``               -- two-tower dot-product score
* ``popularity``        -- log item popularity (catalog prior)
* ``price_affinity``    -- -|log(price / user median price)|
* ``recency``           -- days since the user's last click (-1 if none)
* ``category_affinity`` -- user's historical click rate in the category
* ``item_ctr``          -- item's historical click-through rate

Outputs are calibrated click probabilities: after fitting, a Platt
scaling (``p = sigmoid(a * logit + b)``) is fit on a validation set,
so predicted probabilities match observed click rates. Platt scaling
is used instead of a single temperature because the ranker's raw
scores are systematically low on held-out windows (the dot feature is
inflated on training pairs the retrieval model memorised), and a
temperature alone can only stretch scores toward 0.5 -- it overshoots
the mean. The intercept term fixes the level as well as the slope.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


FEATURE_NAMES = [
    "dot", "popularity", "price_affinity",
    "recency", "category_affinity", "item_ctr",
]


def build_ranking_features(
    df: pd.DataFrame,
    model,  # TwoTowerModel -- duck-typed to avoid a circular import
    catalog: pd.DataFrame,
    user_median_price: pd.Series,
) -> np.ndarray:
    """Build the ranker feature matrix for an impression log.

    ``df`` must already carry the leakage-free history columns produced
    by ``recsys.data.build_history_features``.
    """
    pop = catalog.set_index("item_id")["popularity"]
    item_pop = df["item_id"].map(pop).to_numpy(dtype=float)
    med = df["user_id"].map(user_median_price).to_numpy(dtype=float)
    price_aff = -np.abs(np.log(df["price"].to_numpy(dtype=float)
                               / np.maximum(med, 1.0)))
    dot = model.score(df["user_id"].to_numpy(), df["item_id"].to_numpy())
    X = np.column_stack([
        dot,
        np.log(np.maximum(item_pop, 1e-6)),
        price_aff,
        df["user_days_since_last_click"].to_numpy(dtype=float),
        df["user_category_click_rate"].to_numpy(dtype=float),
        df["item_prior_ctr"].to_numpy(dtype=float),
    ])
    return X


def standardize(X: np.ndarray, mean: np.ndarray | None = None,
                std: np.ndarray | None = None):
    """Z-score standardisation; returns (X_std, mean, std)."""
    mean = X.mean(axis=0) if mean is None else mean
    std = X.std(axis=0) if std is None else std
    std = np.where(std < 1e-8, 1.0, std)
    return (X - mean) / std, mean, std


class Ranker:
    """Logistic-regression ranker with Adam optimisation."""

    def __init__(self, n_features: int, seed: int = 42):
        rng = np.random.default_rng(seed)
        self.weights = rng.normal(0, 0.1, size=n_features)
        self.bias = 0.0
        # Platt scaling parameters (fit on held-out data, see below).
        self.cal_a = 1.0
        self.cal_b = 0.0
        self._m_w = np.zeros(n_features)
        self._v_w = np.zeros(n_features)
        self._m_b = 0.0
        self._v_b = 0.0
        self._step = 0

    @staticmethod
    def _sigmoid(x: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))

    def _logits(self, X: np.ndarray) -> np.ndarray:
        return X @ self.weights + self.bias

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """Calibrated click probability (Platt-scaled sigmoid)."""
        return self._sigmoid(self.cal_a * self._logits(X) + self.cal_b)

    def predict_raw_proba(self, X: np.ndarray) -> np.ndarray:
        """Uncalibrated probability (before Platt scaling)."""
        return self._sigmoid(self._logits(X))

    def fit(self, X: np.ndarray, y: np.ndarray, epochs: int = 300,
            lr: float = 0.05, l2: float = 1e-4,
            verbose: bool = False) -> list[float]:
        """Full-batch Adam training on binary labels; returns loss history."""
        y = np.asarray(y, dtype=float)
        n = len(y)
        history: list[float] = []
        for epoch in range(epochs):
            probs = self._sigmoid(self._logits(X))
            eps = 1e-12
            loss = float(-np.mean(y * np.log(probs + eps)
                                  + (1 - y) * np.log(1 - probs + eps))
                         + l2 * np.sum(self.weights ** 2))
            history.append(loss)
            grad = (probs - y) / n
            g_w = X.T @ grad + 2 * l2 * self.weights
            g_b = float(np.sum(grad))
            self._step += 1
            beta1, beta2 = 0.9, 0.999
            self._m_w = beta1 * self._m_w + (1 - beta1) * g_w
            self._v_w = beta2 * self._v_w + (1 - beta2) * (g_w * g_w)
            self._m_b = beta1 * self._m_b + (1 - beta1) * g_b
            self._v_b = beta2 * self._v_b + (1 - beta2) * (g_b * g_b)
            m_w = self._m_w / (1 - beta1 ** self._step)
            v_w = self._v_w / (1 - beta2 ** self._step)
            m_b = self._m_b / (1 - beta1 ** self._step)
            v_b = self._v_b / (1 - beta2 ** self._step)
            self.weights -= lr * m_w / (np.sqrt(v_w) + 1e-8)
            self.bias -= lr * m_b / (np.sqrt(v_b) + 1e-8)
            if verbose and epoch % 50 == 0:
                print(f"epoch {epoch}  loss={loss:.4f}")
        return history

    def fit_calibration(self, X: np.ndarray, y: np.ndarray,
                        epochs: int = 500, lr: float = 0.1) -> tuple[float, float]:
        """Fit Platt scaling (``p = sigmoid(a * logit + b)``) on held-out
        data by gradient descent on log-loss. Returns ``(a, b)``.

        Initialised at (1, 0), i.e. the identity calibration, so a model
        whose raw scores are already calibrated stays that way.
        """
        y = np.asarray(y, dtype=float)
        logits = self._logits(X)
        a, b = 1.0, 0.0
        for _ in range(epochs):
            probs = self._sigmoid(a * logits + b)
            eps = 1e-12
            grad = (probs - y) / len(y)
            g_a = float(np.sum(grad * logits))
            g_b = float(np.sum(grad))
            a -= lr * g_a
            b -= lr * g_b
        self.cal_a, self.cal_b = float(a), float(b)
        return self.cal_a, self.cal_b
