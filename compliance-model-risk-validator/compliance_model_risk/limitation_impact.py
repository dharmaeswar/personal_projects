"""Limitation-impact analysis: how far model outcomes move when a
model's limitations bite.

A validator's second question is not "does the model work on the
test set" but "how badly does it degrade when its assumptions are
wrong". This module answers it three ways, all on the champion
(logistic-regression) alert model:

1. Parameter estimation error — the fitted coefficients carry
   sampling error. Fisher-information standard errors give a
   coefficient covariance; Monte Carlo draws from it re-score the
   test set and show the spread of ROC-AUC, recall and alert counts.
2. Assumption deviation — a feature is shifted to mimic a broken
   modelling assumption (e.g. the velocity distribution moved after
   a channel change) and outcomes are re-measured.
3. Scenario table — baseline plus each stress, side by side, so the
   model owner sees which limitation costs the most missed
   SAR-worthy cases.
"""

import numpy as np

from .data import FEATURES
from .outcomes import outcomes_summary


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


def coefficient_standard_errors(pipeline, train):
    """Fisher-information standard errors for the champion's coefficients.

    The champion is a StandardScaler + LogisticRegression pipeline, so
    the design matrix is the scaled features plus an intercept column.
    Returns ``(se_intercept, se_coefs)`` with one standard error per
    fitted coefficient, in scaled-feature units.
    """
    scaler = pipeline.named_steps["standardscaler"]
    logit = pipeline.named_steps["logisticregression"]
    x = scaler.transform(train[FEATURES])
    p = pipeline.predict_proba(train[FEATURES])[:, 1]
    w = np.clip(p * (1.0 - p), 1e-6, None)
    design = np.column_stack([np.ones(len(x)), x])
    xtwx = design.T @ (design * w[:, None])
    cov = np.linalg.pinv(xtwx)
    se = np.sqrt(np.maximum(np.diag(cov), 0.0))
    return float(se[0]), se[1:]


def perturbed_scores(pipeline, frame, n_draws=200, seed=7, se_scale=1.0, train=None):
    """Re-score ``frame`` under Monte Carlo coefficient draws.

    Coefficients are drawn as N(fitted, se) using the Fisher standard
    errors; the intercept is drawn the same way. Standard errors come
    from ``train`` when given (the data the model was fit on) and fall
    back to ``frame`` otherwise. Returns an array of shape
    (n_draws, n_rows) of SAR-worthy probabilities.
    """
    scaler = pipeline.named_steps["standardscaler"]
    logit = pipeline.named_steps["logisticregression"]
    coef = logit.coef_[0]
    intercept = float(logit.intercept_[0])
    if train is not None:
        se_intercept, se_coefs = coefficient_standard_errors(pipeline, train)
        se = np.concatenate([[se_intercept], se_coefs])
    else:
        x = scaler.transform(frame[FEATURES])
        p = pipeline.predict_proba(frame[FEATURES])[:, 1]
        w = np.clip(p * (1.0 - p), 1e-6, None)
        design = np.column_stack([np.ones(len(x)), x])
        xtwx = design.T @ (design * w[:, None])
        cov = np.linalg.pinv(xtwx)
        se = np.sqrt(np.maximum(np.diag(cov), 0.0))
    rng = np.random.default_rng(seed)
    draws = rng.normal(
        loc=np.concatenate([[intercept], coef]),
        scale=se * se_scale,
        size=(n_draws, len(coef) + 1),
    )
    x = scaler.transform(frame[FEATURES])
    logits = draws[:, 0][None, :] + x @ draws[:, 1:].T
    return _sigmoid(logits.T)


def limitation_impact(y_true, base_scores, stressed_scores, threshold=0.5):
    """Summarise how outcomes move under stressed scores.

    ``stressed_scores`` is a 2-D array (n_draws, n_rows). Returns the
    baseline outcomes plus the mean and worst-case (lowest recall)
    stressed outcomes and the deltas between them.
    """
    y_true = np.asarray(y_true)
    base = outcomes_summary(y_true, np.asarray(base_scores), threshold)
    stressed = np.asarray(stressed_scores)
    rows = [outcomes_summary(y_true, s, threshold) for s in stressed]
    recalls = np.array([r["recall"] for r in rows])
    aucs = np.array([r["roc_auc"] for r in rows])
    alerts = np.array([r["tp"] + r["fp"] for r in rows])
    worst = rows[int(np.argmin(recalls))]
    return {
        "baseline": base,
        "n_draws": len(rows),
        "mean_roc_auc": float(aucs.mean()),
        "min_roc_auc": float(aucs.min()),
        "mean_recall": float(recalls.mean()),
        "worst_recall": float(worst["recall"]),
        "worst_roc_auc": float(worst["roc_auc"]),
        "mean_alerts": float(alerts.mean()),
        "max_alerts": int(alerts.max()),
        "worst_alerts": int(worst["tp"] + worst["fp"]),
        "delta_recall_mean": float(recalls.mean() - base["recall"]),
        "delta_recall_worst": float(worst["recall"] - base["recall"]),
        "delta_roc_auc_mean": float(aucs.mean() - base["roc_auc"]),
    }


def shift_feature(frame, feature, delta):
    """Copy ``frame`` with one feature shifted by ``delta``.

    A stand-in for a broken assumption: the input distribution moved
    (a channel change, a new product mix) while the model stayed the
    same. Returns a new DataFrame; the input is untouched.
    """
    if feature not in frame.columns:
        raise ValueError(f"unknown feature: {feature}")
    out = frame.copy()
    out[feature] = out[feature] + delta
    return out


def scenario_table(y_true, champion, test, threshold=0.5, n_draws=200, seed=7, train=None):
    """Baseline plus one row per limitation scenario.

    Scenarios: coefficient noise at 1 standard error (Monte Carlo
    mean over draws), a +1.0 shift in 7-day velocity, a +0.5 shift in
    log amount, and a +0.2 shift in structuring proximity. Each row
    carries ROC-AUC, recall, alert count and the recall delta vs
    baseline, so the costliest limitation is visible at a glance.
    """
    from .alert_model import predict_scores

    y_true = np.asarray(y_true)
    base_scores = predict_scores(champion, test)
    base = outcomes_summary(y_true, base_scores, threshold)
    rows = [
        {
            "scenario": "baseline",
            "roc_auc": base["roc_auc"],
            "recall": base["recall"],
            "alerts": base["tp"] + base["fp"],
            "delta_recall": 0.0,
        }
    ]
    stressed = perturbed_scores(champion, test, n_draws=n_draws, seed=seed, train=train)
    impact = limitation_impact(y_true, base_scores, stressed, threshold)
    rows.append(
        {
            "scenario": "coefficient noise (1 SE, mean of draws)",
            "roc_auc": impact["mean_roc_auc"],
            "recall": impact["mean_recall"],
            "alerts": int(round(impact["mean_alerts"])),
            "delta_recall": impact["delta_recall_mean"],
        }
    )
    rows.append(
        {
            "scenario": "coefficient noise (1 SE, worst draw)",
            "roc_auc": impact["worst_roc_auc"],
            "recall": impact["worst_recall"],
            "alerts": impact["worst_alerts"],
            "delta_recall": impact["delta_recall_worst"],
        }
    )
    for feature, delta, label in [
        ("velocity_7d", 1.0, "velocity assumption +1 txn / 7d"),
        ("amount_log", 0.5, "amount assumption +0.5 log"),
        ("structuring_proximity", 0.2, "structuring assumption +0.2"),
    ]:
        shifted = shift_feature(test, feature, delta)
        scores = predict_scores(champion, shifted)
        out = outcomes_summary(y_true, scores, threshold)
        rows.append(
            {
                "scenario": label,
                "roc_auc": out["roc_auc"],
                "recall": out["recall"],
                "alerts": out["tp"] + out["fp"],
                "delta_recall": out["recall"] - base["recall"],
            }
        )
    return rows
