"""Supervised detection classifier, from scratch (stdlib only).

Logistic regression trained by batch gradient descent on standardized
features. No scikit-learn: the training loop, the sigmoid and the
threshold calibration are all explicit so the decision boundary can
be inspected and explained per account.

The decision threshold is calibrated on a held-out split by
maximising F1, mirroring how a detection threshold is picked in
production: precision/recall trade-off first, offline accuracy second.
"""

import math

LEARNING_RATE = 0.5
EPOCHS = 300


def _sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    exp_z = math.exp(z)
    return exp_z / (1.0 + exp_z)


def _mean(values):
    return sum(values) / len(values)


def _stdev(values, mean):
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) or 1.0


class Standardizer:
    """Mean / std scaling fitted on the training split."""

    def __init__(self):
        self.means = []
        self.stdevs = []

    def fit(self, rows):
        self.means = [_mean([r[i] for r in rows]) for i in range(len(rows[0]))]
        self.stdevs = [
            _stdev([r[i] for r in rows], self.means[i]) for i in range(len(rows[0]))
        ]
        return self

    def transform(self, rows):
        return [
            [(v - self.means[i]) / self.stdevs[i] for i, v in enumerate(row)]
            for row in rows
        ]


class LogisticClassifier:
    def __init__(self, learning_rate=LEARNING_RATE, epochs=EPOCHS):
        self.learning_rate = learning_rate
        self.epochs = epochs
        self.weights = []
        self.bias = 0.0
        self.standardizer = Standardizer()

    def fit(self, rows, labels):
        scaled = self.standardizer.fit(rows).transform(rows)
        n_features = len(rows[0])
        self.weights = [0.0] * n_features
        self.bias = 0.0
        n = len(scaled)
        for _ in range(self.epochs):
            grad_w = [0.0] * n_features
            grad_b = 0.0
            for x, y in zip(scaled, labels):
                z = sum(w * xi for w, xi in zip(self.weights, x)) + self.bias
                p = _sigmoid(z)
                err = p - y
                for i in range(n_features):
                    grad_w[i] += err * x[i]
                grad_b += err
            for i in range(n_features):
                self.weights[i] -= self.learning_rate * grad_w[i] / n
            self.bias -= self.learning_rate * grad_b / n
        return self

    def predict_proba(self, rows):
        scaled = self.standardizer.transform(rows)
        return [
            _sigmoid(sum(w * xi for w, xi in zip(self.weights, x)) + self.bias)
            for x in scaled
        ]

    def predict(self, rows, threshold=0.5):
        return [1 if p >= threshold else 0 for p in self.predict_proba(rows)]


def calibrate_threshold(probas, labels):
    """Pick the threshold that maximises F1 on labelled scores.

    Scans the sorted unique probabilities; returns (threshold, f1).
    """
    best_threshold, best_f1 = 0.5, -1.0
    for threshold in sorted(set(probas)):
        preds = [1 if p >= threshold else 0 for p in probas]
        tp = sum(1 for p, y in zip(preds, labels) if p == 1 and y == 1)
        fp = sum(1 for p, y in zip(preds, labels) if p == 1 and y == 0)
        fn = sum(1 for p, y in zip(preds, labels) if p == 0 and y == 1)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if f1 > best_f1:
            best_f1, best_threshold = f1, threshold
    return best_threshold, best_f1
