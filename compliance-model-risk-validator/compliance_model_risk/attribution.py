"""Sensitivity and attribution analysis: which inputs drive the model.

A validator does not stop at "the model scores well". The question the
Model Risk Management Group asks next is: which input moves the score,
and by how much? This module answers it two ways, on the test set:

- **Permutation importance**: shuffle one feature at a time (seeded)
  and measure how much ROC-AUC the champion loses. A feature whose
  shuffle barely matters is not driving the score, however large its
  coefficient looks.
- **One-factor sensitivity**: shift one feature and measure the mean
  score change. Continuous features move by one standard deviation;
  binary flags flip 0 -> 1 on the rows where they are 0, so the shift
  is the mean score change on the affected rows. This is the
  "sensitivity analysis" a validation report owes the model owner.
"""

import numpy as np
from sklearn.metrics import roc_auc_score

from .alert_model import predict_scores
from .data import FEATURES

BINARY_FEATURES = {"cross_border", "night_flag", "new_device"}


def permutation_importance(model, frame, y_true, seed=42):
    """ROC-AUC lost when each feature is shuffled (seeded, deterministic).

    Returns one row per feature, ranked by AUC drop descending:
    feature, base AUC, permuted AUC, and the drop between them.
    """
    y_true = np.asarray(y_true)
    base_scores = predict_scores(model, frame)
    base_auc = float(roc_auc_score(y_true, base_scores))
    rows = []
    for i, feature in enumerate(FEATURES):
        rng = np.random.default_rng(seed + i)
        shuffled = frame.copy()
        shuffled[feature] = rng.permutation(shuffled[feature].to_numpy())
        permuted_auc = float(roc_auc_score(y_true, predict_scores(model, shuffled)))
        rows.append(
            {
                "feature": feature,
                "base_auc": round(base_auc, 4),
                "permuted_auc": round(permuted_auc, 4),
                "auc_drop": round(base_auc - permuted_auc, 4),
            }
        )
    rows.sort(key=lambda r: r["auc_drop"], reverse=True)
    return rows


def sensitivity_bump(model, frame, feature):
    """Mean score change from a one-step increase in one feature.

    Continuous features shift by one standard deviation of the column;
    binary flags flip 0 -> 1 on the rows where they are 0. Returns the
    shift applied, the number of rows it moved, and the mean score
    change (positive means the shift raises the score).
    """
    base = predict_scores(model, frame)
    shifted = frame.copy()
    if feature in BINARY_FEATURES:
        affected = (frame[feature] == 0).to_numpy()
        shifted.loc[affected, feature] = 1.0
        shift = 1.0
        n_affected = int(affected.sum())
    else:
        shift = float(frame[feature].std(ddof=1))
        shifted[feature] = frame[feature] + shift
        n_affected = len(frame)
    new_scores = predict_scores(model, shifted)
    if feature in BINARY_FEATURES:
        mean_change = float(new_scores[affected].mean() - base[affected].mean())
    else:
        mean_change = float(new_scores.mean() - base.mean())
    return {
        "feature": feature,
        "shift": round(shift, 4),
        "rows_affected": n_affected,
        "mean_score_change": round(mean_change, 4),
    }


def attribution_table(model, frame, y_true, seed=42):
    """Permutation importance joined with one-factor sensitivity.

    One row per feature, ranked by ROC-AUC drop, each carrying its
    sensitivity shift and mean score change, so a validator can see
    both "how much the model leans on this input" and "which way it
    pushes the score".
    """
    bumps = {b["feature"]: b for b in (sensitivity_bump(model, frame, f) for f in FEATURES)}
    rows = []
    for row in permutation_importance(model, frame, y_true, seed=seed):
        bump = bumps[row["feature"]]
        rows.append(
            {
                "feature": row["feature"],
                "auc_drop": row["auc_drop"],
                "base_auc": row["base_auc"],
                "permuted_auc": row["permuted_auc"],
                "shift": bump["shift"],
                "mean_score_change": bump["mean_score_change"],
            }
        )
    return rows


def key_driver(rows):
    """The feature with the largest ROC-AUC drop — the model's main driver."""
    return rows[0]["feature"] if rows else None
