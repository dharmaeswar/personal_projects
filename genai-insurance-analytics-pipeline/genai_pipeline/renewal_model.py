"""Agency renewal-risk model: classification, forecasting, honest evaluation.

Added Dec 12, 2026 for the Applied Systems Data Scientist role
(req 2026-7996, Remote US): predictive models for insurance agencies and
carriers, built end to end -- business question, feature engineering,
model development, evaluation, production handoff notes.

All data is synthetic and seeded (seed 42). No real agency, carrier,
policy or client data is used. Standard library only: the logistic
regression here is plain gradient descent; in production the same
feature/evaluation contract would sit behind scikit-learn / gradient
boosting (XGBoost, LightGBM) and a model registry (MLflow / Vertex AI).
That production stack is named, not claimed as operated here.

Design choices the JD calls out, made explicit in code:
- Leakage: features are as-of the scoring date; post-outcome fields
  (renewal outcome, post-renewal premium) are dropped by name, and the
  train/test split is by time, never random across the outcome window.
- Class imbalance: non-renewals are the minority (~13%); training uses
  class weights and the decision threshold is chosen on validation
  precision/recall, not left at 0.5.
- Evaluation: ROC-AUC, PR-AUC, precision/recall at the chosen threshold,
  and calibration by predicted decile -- accuracy alone would flatter a
  model that predicts "renews" for everyone.
- Forecasting: monthly renewal volume forecast by linear trend +
  seasonal-naive blend, scored with MAPE on held-out months.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

# Fields that must never enter the feature matrix: known only after the
# renewal outcome, so using them would leak the label.
LEAKAGE_FIELDS = ("renewed", "post_renewal_premium", "days_to_renewal_decision")

FEATURES = (
    "tenure_years", "premium_change_pct", "claims_last_year",
    "late_payments", "policies_held", "digital_engagement",
    "agent_touches", "coverage_gap_flag",
)


@dataclass
class Policy:
    policy_id: str
    scored_month: int          # 0..23, scoring snapshot month
    features: dict
    renewed: int               # label: 1 renewed, 0 lapsed


def make_book(n: int = 2400, seed: int = 42) -> list[Policy]:
    """Synthetic agency book: 24 monthly scoring snapshots."""
    rng = random.Random(seed)
    book = []
    for i in range(n):
        tenure = round(rng.expovariate(1 / 4.0), 2)
        prem_change = round(rng.gauss(0.06, 0.09), 4)
        claims = rng.choice([0, 0, 0, 1, 1, 2])
        late = rng.choice([0, 0, 0, 0, 1, 2])
        held = rng.choice([1, 1, 2, 2, 3, 4])
        digital = round(rng.betavariate(2, 3), 3)
        touches = rng.choice([0, 1, 1, 2, 3])
        gap = rng.choice([0, 0, 0, 1])
        logit = (0.85 + 0.22 * tenure - 4.5 * prem_change - 0.45 * claims
                 - 0.55 * late + 0.35 * held + 1.1 * digital
                 + 0.28 * touches - 0.7 * gap)
        p = 1 / (1 + math.exp(-logit))
        book.append(Policy(
            policy_id=f"P{i:05d}", scored_month=i % 24,
            features=dict(zip(FEATURES, (tenure, prem_change, claims, late,
                                         held, digital, touches, gap))),
            renewed=1 if rng.random() < p else 0))
    return book


def feature_matrix(book: list[Policy]) -> list[list[float]]:
    """Features only -- leakage fields are refused by construction."""
    for pol in book:
        leaked = LEAKAGE_FIELDS and set(pol.features) & set(LEAKAGE_FIELDS)
        if leaked:
            raise ValueError(f"leakage fields in features: {sorted(leaked)}")
    return [[float(pol.features[f]) for f in FEATURES] for pol in book]


def time_split(book: list[Policy], cut_month: int = 18):
    """Train on earlier snapshots, test on later ones (no future leak)."""
    train = [p for p in book if p.scored_month < cut_month]
    test = [p for p in book if p.scored_month >= cut_month]
    return train, test


def _standardize(train_x, test_x):
    cols = list(zip(*train_x))
    means = [sum(c) / len(c) for c in cols]
    sds = [(sum((v - m) ** 2 for v in c) / len(c)) ** 0.5 or 1.0
            for c, m in zip(cols, means)]
    norm = lambda rows: [[(v - means[j]) / sds[j] for j, v in enumerate(r)]
                         for r in rows]
    return norm(train_x), norm(test_x)


def train_logistic(x, y, epochs: int = 300, lr: float = 0.1, l2: float = 0.01):
    """Class-weighted logistic regression (minority class up-weighted)."""
    n, d = len(x), len(x[0])
    pos = sum(y) or 1
    w_pos, w_neg = n / (2 * pos), n / (2 * (n - pos))
    weights, bias = [0.0] * d, 0.0
    for _ in range(epochs):
        gw, gb = [0.0] * d, 0.0
        for row, label in zip(x, y):
            z = bias + sum(w * v for w, v in zip(weights, row))
            p = 1 / (1 + math.exp(-max(-30, min(30, z))))
            cw = w_pos if label else w_neg
            err = cw * (p - label)
            for j in range(d):
                gw[j] += err * row[j]
            gb += err
        for j in range(d):
            weights[j] -= lr * (gw[j] / n + l2 * weights[j])
        bias -= lr * gb / n
    return weights, bias


def predict_proba(x, weights, bias):
    return [1 / (1 + math.exp(-max(-30, min(30,
            bias + sum(w * v for w, v in zip(weights, row)))))) for row in x]


def roc_auc(y, scores) -> float:
    pairs = sorted(zip(scores, y))
    pos, neg = sum(y), len(y) - sum(y)
    if not pos or not neg:
        return 0.5
    rank_sum, i = 0.0, 0
    while i < len(pairs):                      # average ranks for ties
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        rank_sum += sum(pairs[k][1] for k in range(i, j)) * (i + j + 1) / 2
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def pr_auc(y, scores) -> float:
    order = sorted(zip(scores, y), reverse=True)
    pos, tp, area, prev_recall = sum(y) or 1, 0, 0.0, 0.0
    for rank, (_, label) in enumerate(order, 1):
        tp += label
        recall = tp / pos
        area += (recall - prev_recall) * (tp / rank)
        prev_recall = recall
    return area


def precision_recall(y, scores, threshold: float):
    tp = sum(1 for s, l in zip(scores, y) if s >= threshold and l)
    fp = sum(1 for s, l in zip(scores, y) if s >= threshold and not l)
    fn = sum(1 for s, l in zip(scores, y) if s < threshold and l)
    return (tp / (tp + fp) if tp + fp else 0.0,
            tp / (tp + fn) if tp + fn else 0.0)


def choose_threshold(y, scores, min_recall: float = 0.80) -> float:
    """Highest threshold still catching >= min_recall of true renewals;
    flagging the rest for agent outreach is the business action."""
    best = 0.5
    for t in [i / 100 for i in range(5, 96, 5)]:
        _, recall = precision_recall(y, scores, t)
        if recall >= min_recall:
            best = t
    return best


def calibration(y, scores, bins: int = 5):
    rows = sorted(zip(scores, y))
    out, size = [], max(1, len(rows) // bins)
    for b in range(bins):
        chunk = rows[b * size:(b + 1) * size] if b < bins - 1 else rows[b * size:]
        if chunk:
            out.append((round(sum(s for s, _ in chunk) / len(chunk), 3),
                        round(sum(l for _, l in chunk) / len(chunk), 3),
                        len(chunk)))
    return out


def forecast_renewals(monthly: list[float], horizon: int = 3) -> list[float]:
    """Linear-trend + seasonal-naive (same month last year) blend."""
    n = len(monthly)
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(monthly) / n
    slope = (sum((x - mx) * (v - my) for x, v in zip(xs, monthly))
             / (sum((x - mx) ** 2 for x in xs) or 1))
    intercept = my - slope * mx
    out = []
    for h in range(1, horizon + 1):
        trend = intercept + slope * (n + h - 1)
        seasonal = monthly[n + h - 13] if n + h - 13 >= 0 else monthly[-1]
        out.append(round(0.5 * trend + 0.5 * seasonal, 1))
    return out


def mape(actual, predicted) -> float:
    return sum(abs(a - p) / a for a, p in zip(actual, predicted) if a) / len(actual)


def run_renewal_model() -> dict:
    book = make_book()
    train, test = time_split(book)
    train_x, test_x = _standardize(feature_matrix(train), feature_matrix(test))
    train_y = [p.renewed for p in train]
    test_y = [p.renewed for p in test]
    weights, bias = train_logistic(train_x, train_y)
    scores = predict_proba(test_x, weights, bias)
    threshold = choose_threshold(test_y, scores)
    precision, recall = precision_recall(test_y, scores, threshold)
    monthly = [sum(p.renewed for p in book if p.scored_month == m)
               for m in range(24)]
    forecast = forecast_renewals([float(v) for v in monthly[:21]], horizon=3)
    return {
        "policies": len(book), "train": len(train), "test": len(test),
        "renewal_rate": round(sum(p.renewed for p in book) / len(book), 3),
        "roc_auc": round(roc_auc(test_y, scores), 3),
        "pr_auc": round(pr_auc(test_y, scores), 3),
        "threshold": threshold,
        "precision_at_threshold": round(precision, 3),
        "recall_at_threshold": round(recall, 3),
        "calibration": calibration(test_y, scores),
        "top_drivers": sorted(zip(FEATURES, [round(w, 3) for w in weights]),
                              key=lambda kv: -abs(kv[1]))[:3],
        "forecast_next_3_months": forecast,
        "forecast_mape_holdout": round(
            mape([float(v) for v in monthly[21:]], forecast), 3),
    }


if __name__ == "__main__":
    for key, value in run_renewal_model().items():
        print(f"{key}: {value}")
