"""Small logistic-regression model with JSON checkpoints.

Deliberately a plain NumPy model, not a hosted LLM: the harness is about the
fine-tuning loop (train, checkpoint, select, evaluate, gate), and a small
trainable model keeps every step inspectable and reproducible.
"""

import json
import os

import numpy as np


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


class LogisticModel:
    def __init__(self, n_features, seed=0):
        rng = np.random.default_rng(seed)
        self.weights = rng.normal(0, 0.1, size=n_features)
        self.bias = 0.0
        self.n_features = n_features

    def predict_proba(self, X):
        X = np.asarray(X, dtype=float)
        return _sigmoid(X @ self.weights + self.bias)

    def predict(self, X):
        return (self.predict_proba(X) >= 0.5).astype(int)

    def loss(self, X, y, l2=1e-3):
        p = np.clip(self.predict_proba(X), 1e-9, 1 - 1e-9)
        y = np.asarray(y, dtype=float)
        ce = -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))
        return float(ce + l2 * float(np.sum(self.weights ** 2)))

    def gradient_step(self, X, y, lr, l2=1e-3):
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        p = self.predict_proba(X)
        err = p - y
        grad_w = X.T @ err / len(y) + 2 * l2 * self.weights
        grad_b = float(np.mean(err))
        self.weights = self.weights - lr * grad_w
        self.bias = self.bias - lr * grad_b

    def to_dict(self):
        return {
            "weights": [float(w) for w in self.weights],
            "bias": float(self.bias),
            "n_features": int(self.n_features),
        }

    @classmethod
    def from_dict(cls, d):
        m = cls(d["n_features"])
        m.weights = np.array(d["weights"], dtype=float)
        m.bias = float(d["bias"])
        return m

    def save_checkpoint(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load_checkpoint(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))
