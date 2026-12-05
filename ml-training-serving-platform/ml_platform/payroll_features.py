"""Payroll feature engineering + exception model.

Added Dec 5, 2026 for the Workday Machine Learning Engineer, Payroll role:
the same training / evaluation / serving stack as the rest of this platform,
applied to synthetic payroll pay-period records.

A payroll record is one employee's one pay period. The model predicts
whether the record needs a payroll administrator's review before the run is
finalised — the predictive-analytics use case in the Payroll AI and Data
team's remit (catch incorrect pay before employees are paid, instead of
after). Features are engineered from raw pay-period fields, never taken
raw: overtime share, gross-pay variance against the prior period,
deduction ratio, and timecard-edit rate are the signals that separate a
routine period from one that needs a human look.

All data is synthetic, generated with a seeded RNG. No real employee,
payroll, or Workday data is used anywhere.
"""

import math
import random

from .data import scale_features
from .training import LogisticModel, evaluate

PAYROLL_FEATURES = [
    "hours_worked",
    "overtime_share",
    "hourly_rate",
    "gross_variance",
    "deduction_ratio",
    "timecard_edits",
    "tenure_years",
    "pay_period_days",
]


def featurize_payroll_record(raw):
    """Engineer model features from one raw pay-period record.

    Raw fields: hours_worked, overtime_hours, hourly_rate, prior_gross,
    current_gross, deductions, timecard_edits, tenure_years,
    pay_period_days. Ratios are guarded against zero denominators so a
    first period (prior_gross 0) or a salaried record (0 overtime) never
    divides by zero.
    """
    hours = float(raw.get("hours_worked", 0.0))
    overtime = float(raw.get("overtime_hours", 0.0))
    prior_gross = float(raw.get("prior_gross", 0.0))
    current_gross = float(raw.get("current_gross", 0.0))
    deductions = float(raw.get("deductions", 0.0))
    overtime_share = overtime / hours if hours > 0 else 0.0
    gross_variance = (
        (current_gross - prior_gross) / prior_gross if prior_gross > 0 else 0.0
    )
    deduction_ratio = deductions / current_gross if current_gross > 0 else 0.0
    return {
        "hours_worked": hours,
        "overtime_share": round(overtime_share, 4),
        "hourly_rate": float(raw.get("hourly_rate", 0.0)),
        "gross_variance": round(gross_variance, 4),
        "deduction_ratio": round(deduction_ratio, 4),
        "timecard_edits": int(raw.get("timecard_edits", 0)),
        "tenure_years": float(raw.get("tenure_years", 0.0)),
        "pay_period_days": int(raw.get("pay_period_days", 14)),
    }


def generate_payroll_records(n, seed=42):
    """Return a list of (features dict, label int) synthetic pay periods.

    Label 1 means the record needs administrator review. The label comes
    from a known logistic rule plus noise, so a trained model can recover
    real signal: large gross swings, heavy deductions, many timecard edits,
    and high overtime share all raise the review probability.
    """
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        hours = rng.uniform(60, 90)
        overtime = rng.choice([0.0, 0.0, rng.uniform(0, 12)])
        rate = rng.uniform(18, 85)
        prior_gross = hours * rate * rng.uniform(0.95, 1.05)
        swing = rng.uniform(-0.25, 0.35)
        current_gross = prior_gross * (1 + swing)
        deductions = current_gross * rng.uniform(0.08, 0.45)
        edits = rng.choice([0, 0, 0, 1, 1, 2, 3, 5])
        tenure = rng.uniform(0.1, 20.0)
        raw = {
            "hours_worked": round(hours, 2),
            "overtime_hours": round(overtime, 2),
            "hourly_rate": round(rate, 2),
            "prior_gross": round(prior_gross, 2),
            "current_gross": round(current_gross, 2),
            "deductions": round(deductions, 2),
            "timecard_edits": edits,
            "tenure_years": round(tenure, 2),
            "pay_period_days": 14,
        }
        features = featurize_payroll_record(raw)
        z = (
            -2.0
            + 9.0 * abs(features["gross_variance"])
            + 4.0 * features["deduction_ratio"]
            + 0.45 * features["timecard_edits"]
            + 3.0 * features["overtime_share"]
            - 0.02 * features["tenure_years"]
        )
        label = 1 if rng.random() < _sigmoid(z) else 0
        rows.append((features, label))
    return rows


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x)) if x >= -700 else 0.0


def train_payroll_model(rows, epochs=300, lr=0.1, seed=7):
    """Train a logistic-regression exception model on payroll rows."""
    X = [[float(r[0][f]) for f in PAYROLL_FEATURES] for r in rows]
    y = [r[1] for r in rows]
    Xs, means, stds = scale_features(X)
    rng = random.Random(seed)
    weights = [rng.uniform(-0.1, 0.1) for _ in PAYROLL_FEATURES]
    bias = 0.0
    n = len(Xs)
    for _ in range(epochs):
        grad_w = [0.0] * len(PAYROLL_FEATURES)
        grad_b = 0.0
        for xi, yi in zip(Xs, y):
            z = bias + sum(w * v for w, v in zip(weights, xi))
            p = _sigmoid(z)
            err = p - yi
            for j in range(len(weights)):
                grad_w[j] += err * xi[j]
            grad_b += err
        weights = [w - lr * g / n for w, g in zip(weights, grad_w)]
        bias -= lr * grad_b / n
    return LogisticModel(weights, bias, means, stds, features=list(PAYROLL_FEATURES))


def evaluate_payroll_model(model, rows):
    """Accuracy, precision, recall, AUC on held-out payroll rows."""
    return evaluate(model, rows)


def run_payroll_pipeline(n_train=2000, n_test=500, seed=42, **train_kwargs):
    """Generate records, train, evaluate. Returns (model, metrics, rows)."""
    rows = generate_payroll_records(n_train + n_test, seed=seed)
    train_rows, test_rows = rows[:n_train], rows[n_train:]
    model = train_payroll_model(train_rows, **train_kwargs)
    metrics = evaluate_payroll_model(model, test_rows)
    return model, metrics, rows


def flag_exceptions(records, model, threshold=0.5):
    """Score raw pay-period records; return flagged ones, highest score first.

    Each flagged record carries its score and the two features that pushed
    it hardest toward review (largest |weight x scaled value|), so an
    administrator sees why the model flagged it instead of just a number.
    """
    flagged = []
    for raw in records:
        features = featurize_payroll_record(raw)
        score = model.predict_proba(features)
        if score >= threshold:
            scaled = [
                (f, (features[f] - m) / s)
                for f, m, s in zip(model.features, model.means, model.stds)
            ]
            contributions = sorted(
                (
                    (abs(w * v), f)
                    for (f, v), w in zip(scaled, model.weights)
                ),
                reverse=True,
            )
            flagged.append(
                {
                    "record": raw,
                    "score": round(score, 4),
                    "top_reasons": [f for _, f in contributions[:2]],
                }
            )
    flagged.sort(key=lambda item: item["score"], reverse=True)
    return flagged
