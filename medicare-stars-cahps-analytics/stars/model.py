"""Predictive model: logistic regression from scratch (standard library only).

Predicts the probability that a member gives a low CAHPS overall rating
(0-6 on the 0-10 scale) from age, chronic-condition count, complaint count
and tenure. Gradient descent with L2 regularization on standardized
features; AUC is computed by the Mann-Whitney rank method.
"""
from __future__ import annotations

import math

FEATURES = ["age", "chronic_conditions", "complaints", "tenure_months"]


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def _standardize(rows: list[list[float]]) -> tuple[list[list[float]], list[float], list[float]]:
    means = [sum(col) / len(col) for col in zip(*rows)]
    sds = []
    for j, col in enumerate(zip(*rows)):
        var = sum((x - means[j]) ** 2 for x in col) / len(col)
        sds.append(math.sqrt(var) or 1.0)
    scaled = [[(x - means[j]) / sds[j] for j, x in enumerate(row)] for row in rows]
    return scaled, means, sds


def train_logistic(
    members: list[dict], epochs: int = 400, lr: float = 0.1, l2: float = 0.01
) -> dict:
    """Fit logistic regression on member rows; returns weights, means, sds."""
    X = [[float(m[f]) for f in FEATURES] for m in members]
    y = [int(m["low_rating"]) for m in members]
    Xs, means, sds = _standardize(X)
    w = [0.0] * len(FEATURES)
    b = 0.0
    n = len(Xs)
    for _ in range(epochs):
        gw = [0.0] * len(FEATURES)
        gb = 0.0
        for xi, yi in zip(Xs, y):
            p = _sigmoid(sum(wj * xj for wj, xj in zip(w, xi)) + b)
            err = p - yi
            for j in range(len(FEATURES)):
                gw[j] += err * xi[j]
            gb += err
        for j in range(len(FEATURES)):
            w[j] -= lr * (gw[j] / n + l2 * w[j])
        b -= lr * gb / n
    return {"weights": w, "bias": b, "means": means, "sds": sds, "features": FEATURES}


def predict_proba(model: dict, member: dict) -> float:
    """Probability of a low CAHPS rating for one member row."""
    z = model["bias"]
    for j, f in enumerate(model["features"]):
        z += model["weights"][j] * (float(member[f]) - model["means"][j]) / model["sds"][j]
    return _sigmoid(z)


def auc(members: list[dict], scores: list[float]) -> float:
    """Mann-Whitney AUC for binary labels against predicted scores."""
    pos = [s for m, s in zip(members, scores) if m["low_rating"] == 1]
    neg = [s for m, s in zip(members, scores) if m["low_rating"] == 0]
    if not pos or not neg:
        return 0.5
    wins = 0.0
    for p in pos:
        for q in neg:
            if p > q:
                wins += 1.0
            elif p == q:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def train_test_split(members: list[dict], test_frac: float = 0.3, seed: int = 7) -> tuple[list[dict], list[dict]]:
    """Deterministic shuffle split; seed fixed so results reproduce."""
    import random

    rows = list(members)
    random.Random(seed).shuffle(rows)
    cut = int(len(rows) * (1 - test_frac))
    return rows[:cut], rows[cut:]
