"""Feature engineering, model selection and hyperparameter tuning.

The training side of the ML platform: turn raw feed/ranking events into
model-ready features, train gradient-boosted trees (XGBoost-style) with
k-fold cross-validation, search hyperparameters, and pick a winner only
when it clears a holdout floor. Pure standard library, deterministic,
seeded — the same code runs in CI and in the demo.

Nothing here calls a real training framework or a real model host: the
boosted-trees implementation is written from scratch so the platform can
be exercised end to end without a GPU cluster or a Spark job.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass


# ---------------------------------------------------------------- features

def build_features(raw: dict) -> dict:
    """Engineer ranking features from one raw feed event.

    Input keys (all counts are non-negative ints, hours is a float):
    upvotes, downvotes, comments, shares, hours_since_post,
    author_post_count, community_members. Missing keys default to 0.
    Output is a flat dict of floats, safe for the boosted-trees trainer.
    """
    up = float(raw.get("upvotes", 0))
    down = float(raw.get("downvotes", 0))
    comments = float(raw.get("comments", 0))
    shares = float(raw.get("shares", 0))
    hours = float(raw.get("hours_since_post", 0))
    author_posts = float(raw.get("author_post_count", 0))
    members = float(raw.get("community_members", 0))

    total_votes = up + down
    upvote_ratio = up / total_votes if total_votes > 0 else 0.5
    controversy = 1.0 - abs(up - down) / total_votes if total_votes > 0 else 0.0
    engagement = comments + shares + total_votes
    return {
        "total_votes": total_votes,
        "upvote_ratio": round(upvote_ratio, 4),
        "controversy": round(controversy, 4),
        "engagement": engagement,
        "log_engagement": round(math.log1p(engagement), 4),
        "recency": round(1.0 / (1.0 + max(hours, 0.0)), 4),
        "author_activity": round(math.log1p(author_posts), 4),
        "community_size": round(math.log1p(members), 4),
        "comment_rate": round(comments / engagement, 4) if engagement > 0 else 0.0,
    }


FEATURE_ORDER = (
    "total_votes", "upvote_ratio", "controversy", "engagement",
    "log_engagement", "recency", "author_activity", "community_size",
    "comment_rate",
)


def features_to_matrix(rows: list[dict]) -> list[list[float]]:
    """Convert engineered feature dicts to rows in a fixed column order."""
    return [[float(r[name]) for name in FEATURE_ORDER] for r in rows]


# ------------------------------------------------------------------ metrics

def auc_score(y_true: list[int], y_score: list[float]) -> float:
    """Rank-based ROC AUC. Raises ValueError without both classes."""
    pairs = sorted(zip(y_score, y_true), reverse=True)
    n_pos = sum(y_true)
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        raise ValueError("AUC needs at least one positive and one negative label")
    correct = 0.0
    seen_neg = 0
    for _, label in pairs:
        if label == 1:
            correct += n_neg - seen_neg
        else:
            seen_neg += 1
    return round(correct / (n_pos * n_neg), 4)


def accuracy_score(y_true: list[int], y_pred: list[int]) -> float:
    if not y_true:
        raise ValueError("accuracy needs at least one label")
    hits = sum(1 for a, b in zip(y_true, y_pred) if a == b)
    return round(hits / len(y_true), 4)


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


# ------------------------------------------------------- gradient boosting

@dataclass
class _Stump:
    feature: int
    threshold: float
    left_value: float
    right_value: float


class GradientBoostedTrees:
    """Binary gradient-boosted trees (XGBoost-style), written from scratch.

    Decision stumps with an XGBoost-style gain split and leaf weights
    (-G / (H + lambda)), log-loss gradients, learning-rate shrinkage.
    Small and slow on purpose: it exists to prove the platform's
    train -> tune -> select -> register path, not to win benchmarks.
    """

    def __init__(self, n_estimators: int = 10, learning_rate: float = 0.3,
                 min_samples_leaf: int = 5, reg_lambda: float = 1.0):
        if n_estimators < 1:
            raise ValueError("n_estimators must be >= 1")
        if not 0 < learning_rate <= 1:
            raise ValueError("learning_rate must be in (0, 1]")
        if min_samples_leaf < 1:
            raise ValueError("min_samples_leaf must be >= 1")
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.min_samples_leaf = min_samples_leaf
        self.reg_lambda = reg_lambda
        self.base_score = 0.0
        self.trees: list[_Stump] = []
        self.n_features = 0

    def _best_stump(self, X, grads, hess, scores):
        best = None
        best_gain = 0.0
        n = len(X)
        total_g = sum(grads)
        total_h = sum(hess)
        for f in range(self.n_features):
            order = sorted(range(n), key=lambda i: X[i][f])
            left_g = left_h = 0.0
            left_n = 0
            for k in range(n - 1):
                i = order[k]
                left_g += grads[i]
                left_h += hess[i]
                left_n += 1
                j = order[k + 1]
                if X[i][f] == X[j][f]:
                    continue
                right_n = n - left_n
                if left_n < self.min_samples_leaf or right_n < self.min_samples_leaf:
                    continue
                right_g = total_g - left_g
                right_h = total_h - left_h
                gain = 0.5 * (
                    left_g * left_g / (left_h + self.reg_lambda)
                    + right_g * right_g / (right_h + self.reg_lambda)
                    - total_g * total_g / (total_h + self.reg_lambda)
                )
                if gain > best_gain:
                    best_gain = gain
                    threshold = (X[i][f] + X[j][f]) / 2.0
                    best = _Stump(
                        feature=f, threshold=threshold,
                        left_value=-left_g / (left_h + self.reg_lambda),
                        right_value=-right_g / (right_h + self.reg_lambda),
                    )
        return best

    def fit(self, X: list[list[float]], y: list[int]) -> "GradientBoostedTrees":
        if not X or len(X) != len(y):
            raise ValueError("X and y must be non-empty and the same length")
        self.n_features = len(X[0])
        pos = sum(y) / len(y)
        pos = min(max(pos, 1e-6), 1 - 1e-6)
        self.base_score = math.log(pos / (1 - pos))
        scores = [self.base_score] * len(y)
        self.trees = []
        for _ in range(self.n_estimators):
            probs = [_sigmoid(s) for s in scores]
            grads = [p - t for p, t in zip(probs, y)]
            hess = [max(p * (1 - p), 1e-6) for p in probs]
            stump = self._best_stump(X, grads, hess, scores)
            if stump is None:
                break
            self.trees.append(stump)
            for i, row in enumerate(X):
                step = (stump.left_value if row[stump.feature] <= stump.threshold
                        else stump.right_value)
                scores[i] += self.learning_rate * step
        return self

    def _raw_score(self, row: list[float]) -> float:
        total = self.base_score
        for tree in self.trees:
            step = (tree.left_value if row[tree.feature] <= tree.threshold
                    else tree.right_value)
            total += self.learning_rate * step
        return total

    def predict_proba(self, X: list[list[float]]) -> list[float]:
        return [_sigmoid(self._raw_score(row)) for row in X]

    def predict(self, X: list[list[float]]) -> list[int]:
        return [1 if p >= 0.5 else 0 for p in self.predict_proba(X)]


# ------------------------------------------------- cross-validation / search

def kfold_indices(n: int, k: int = 5, seed: int = 42) -> list[list[int]]:
    """Deterministic shuffled fold indices; every index appears exactly once."""
    if k < 2:
        raise ValueError("k must be >= 2")
    if n < k:
        raise ValueError("need at least k rows for k folds")
    idx = list(range(n))
    random.Random(seed).shuffle(idx)
    folds: list[list[int]] = [[] for _ in range(k)]
    for pos, i in enumerate(idx):
        folds[pos % k].append(i)
    return folds


def cross_validate(make_model, X, y, k: int = 5, seed: int = 42) -> dict:
    """Mean AUC across k folds for a model built by make_model()."""
    fold_aucs = []
    for fold in kfold_indices(len(X), k, seed):
        test_idx = set(fold)
        train_idx = [i for i in range(len(X)) if i not in test_idx]
        model = make_model()
        model.fit([X[i] for i in train_idx], [y[i] for i in train_idx])
        fold_aucs.append(auc_score([y[i] for i in fold],
                                   model.predict_proba([X[i] for i in fold])))
    mean_auc = round(sum(fold_aucs) / len(fold_aucs), 4)
    return {"mean_auc": mean_auc, "fold_aucs": fold_aucs}


def grid_search(configs: list[dict], X, y, k: int = 5) -> list[dict]:
    """Rank hyperparameter configs by cross-validated AUC, best first."""
    ranked = []
    for config in configs:
        result = cross_validate(
            lambda c=config: GradientBoostedTrees(**c), X, y, k=k)
        ranked.append({"config": config, **result})
    ranked.sort(key=lambda r: r["mean_auc"], reverse=True)
    return ranked


def select_model(ranked: list[dict], holdout_aucs: list[float],
                 min_holdout_auc: float = 0.70,
                 max_cv_holdout_gap: float = 0.10) -> dict:
    """Pick the best config only if its holdout AUC clears the floor.

    holdout_aucs is aligned with ranked (same order). Returns a promotion
    decision: the winning config, or a rejection naming the reason — a
    model that wins CV but fails holdout is never promoted.
    """
    if not ranked or len(holdout_aucs) != len(ranked):
        raise ValueError("ranked configs and holdout AUCs must align")
    best = ranked[0]
    holdout = holdout_aucs[0]
    if holdout < min_holdout_auc:
        return {"decision": "reject", "selected": None,
                "reason": f"holdout AUC {holdout} below floor {min_holdout_auc}"}
    if best["mean_auc"] - holdout > max_cv_holdout_gap:
        return {"decision": "reject", "selected": None,
                "reason": (f"CV-holdout gap {round(best['mean_auc'] - holdout, 4)} "
                           f"above {max_cv_holdout_gap}: likely overfit")}
    return {"decision": "promote", "selected": best["config"],
            "reason": (f"CV AUC {best['mean_auc']}, holdout AUC {holdout} "
                       f"clears floor {min_holdout_auc}")}
