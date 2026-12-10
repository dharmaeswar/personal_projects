"""Member high-cost risk model: build, validate, deploy-check, monitor.

Added Dec 10, 2026 for CVS Health Data Scientist, Pharmacy Benefits
(R1069422-1): 1+ years production Python/SQL, 1+ years building,
validating and deploying ML/statistical/LLM models, Git.

A logistic-regression model (numpy gradient descent, no black box)
predicts which synthetic members become high pharmacy-cost next quarter
from age band, chronic-condition count, prior claims, adherence and
specialty-tier share. Validation is a seeded train/holdout split with
AUC, calibration bins and a PSI drift check between periods; member
segments roll up through SQLite SQL, the production reporting shape.
The stakeholder summary is a deterministic template over the validated
numbers — it is NOT an LLM, and no LLM experience is claimed here.

All members are synthetic and seeded. No real member, claim or PBM
data is used, and nothing describes a real CVS Health system.
"""
from __future__ import annotations

import sqlite3

import numpy as np

FEATURES = ("age_band", "chronic_count", "prior_claims", "adherence",
            "specialty_share")
_TRUE_W = np.array([0.35, 0.55, 0.06, -1.60, 2.20])
_TRUE_B = -2.40


def synthetic_members(n=4000, seed=1069422, drift=0.0):
    """Seeded synthetic members: (X features, y high-cost label).

    ``drift`` shifts prior-claims volume to simulate a later period for
    the PSI drift monitor.
    """
    rng = np.random.default_rng(seed)
    age_band = rng.integers(0, 5, n).astype(float)
    chronic = rng.poisson(1.4, n).astype(float)
    prior = rng.poisson(6.0 + drift, n).astype(float)
    adherence = np.clip(rng.normal(0.78, 0.16, n), 0.0, 1.0)
    specialty = np.clip(rng.beta(1.2, 6.0, n), 0.0, 1.0)
    X = np.column_stack([age_band, chronic, prior, adherence, specialty])
    logit = X @ _TRUE_W + _TRUE_B + rng.normal(0.0, 0.7, n)
    y = (rng.random(n) < 1.0 / (1.0 + np.exp(-logit))).astype(int)
    return X, y


def _standardize(X, mean=None, std=None):
    mean = X.mean(axis=0) if mean is None else mean
    std = X.std(axis=0) if std is None else std
    std = np.where(std == 0, 1.0, std)
    return (X - mean) / std, mean, std


def train_logistic(X, y, epochs=600, lr=0.15, l2=1e-3):
    """Fit logistic regression by full-batch gradient descent."""
    Xs, mean, std = _standardize(X)
    w = np.zeros(X.shape[1])
    b = 0.0
    for _ in range(epochs):
        p = 1.0 / (1.0 + np.exp(-(Xs @ w + b)))
        err = p - y
        w -= lr * (Xs.T @ err / len(y) + l2 * w)
        b -= lr * err.mean()
    return {"weights": w, "bias": b, "mean": mean, "std": std}


def predict_proba(model, X):
    Xs, _, _ = _standardize(X, model["mean"], model["std"])
    return 1.0 / (1.0 + np.exp(-(Xs @ model["weights"] + model["bias"])))


def auc_score(y, p):
    """Rank AUC with tie handling (Mann-Whitney form)."""
    order = np.argsort(p)
    ranks = np.empty(len(p), dtype=float)
    ranks[order] = np.arange(1, len(p) + 1)
    # average ranks for ties
    sorted_p = p[order]
    i = 0
    while i < len(p):
        j = i
        while j + 1 < len(p) and sorted_p[j + 1] == sorted_p[i]:
            j += 1
        if j > i:
            ranks[order[i:j + 1]] = ranks[order[i:j + 1]].mean()
        i = j + 1
    pos, neg = y == 1, y == 0
    if pos.sum() == 0 or neg.sum() == 0:
        raise ValueError("AUC needs both classes present")
    return float((ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2)
                 / (pos.sum() * neg.sum()))


def calibration_bins(y, p, bins=5):
    """Mean predicted vs observed rate per probability bin."""
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    edges[0], edges[-1] = -1e-9, 1.0 + 1e-9
    out = []
    for i in range(bins):
        mask = (p > edges[i]) & (p <= edges[i + 1])
        if mask.sum():
            out.append({"bin": i, "n": int(mask.sum()),
                        "predicted": float(p[mask].mean()),
                        "observed": float(y[mask].mean())})
    return out


def population_stability_index(expected, actual, bins=10):
    """PSI between two score distributions; >0.25 is a drift alarm."""
    edges = np.quantile(expected, np.linspace(0, 1, bins + 1))
    edges[0], edges[-1] = -np.inf, np.inf
    e = np.histogram(expected, edges)[0] / len(expected)
    a = np.histogram(actual, edges)[0] / len(actual)
    e = np.clip(e, 1e-4, None)
    a = np.clip(a, 1e-4, None)
    return float(np.sum((a - e) * np.log(a / e)))


def segment_rollup_sql(X, y, p):
    """Load scored members into SQLite; SQL rollup by risk segment."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE members (age_band REAL, chronic_count REAL,"
                " prior_claims REAL, adherence REAL, specialty_share REAL,"
                " high_cost INTEGER, risk_score REAL)")
    con.executemany("INSERT INTO members VALUES (?,?,?,?,?,?,?)",
                    [(*row, int(yi), float(pi))
                     for row, yi, pi in zip(X, y, p)])
    rows = con.execute(
        "SELECT CASE WHEN risk_score >= 0.5 THEN 'high'"
        " WHEN risk_score >= 0.25 THEN 'medium' ELSE 'low' END AS segment,"
        " COUNT(*), AVG(high_cost), AVG(risk_score)"
        " FROM members GROUP BY segment ORDER BY AVG(risk_score) DESC"
    ).fetchall()
    con.close()
    return [{"segment": s, "members": n, "observed_rate": float(r),
             "mean_score": float(m)} for s, n, r, m in rows]


def validate_member_model(n=4000, seed=1069422):
    """End-to-end: train/holdout split, validate, drift-check, summarize."""
    X, y = synthetic_members(n=n, seed=seed)
    rng = np.random.default_rng(seed + 1)
    idx = rng.permutation(n)
    cut = int(0.75 * n)
    train_idx, hold_idx = idx[:cut], idx[cut:]
    model = train_logistic(X[train_idx], y[train_idx])
    p_hold = predict_proba(model, X[hold_idx])
    # Later period with shifted claim volume for the drift monitor.
    X_later, _ = synthetic_members(n=n, seed=seed + 7, drift=2.0)
    psi = population_stability_index(p_hold, predict_proba(model, X_later))
    segments = segment_rollup_sql(X[hold_idx], y[hold_idx], p_hold)
    result = {
        "members": n,
        "holdout": int(len(hold_idx)),
        "base_rate": float(y.mean()),
        "holdout_auc": auc_score(y[hold_idx], p_hold),
        "calibration": calibration_bins(y[hold_idx], p_hold),
        "drift_psi": psi,
        "drift_alarm": psi > 0.25,
        "segments": segments,
        "top_feature": FEATURES[int(np.argmax(np.abs(model["weights"])))],
    }
    result["summary"] = stakeholder_summary(result)
    return result


def stakeholder_summary(result):
    """Deterministic plain-English summary of validated numbers (not an LLM)."""
    high = next((s for s in result["segments"] if s["segment"] == "high"),
                None)
    drift = ("drift alarm raised (PSI %.3f) — retrain review needed"
             % result["drift_psi"] if result["drift_alarm"] else
             "no material drift (PSI %.3f)" % result["drift_psi"])
    high_txt = ("the high-risk segment holds %d holdout members with a "
                "%.1f%% observed high-cost rate"
                % (high["members"], 100 * high["observed_rate"])
                if high else "no member scored into the high-risk segment")
    return ("Holdout AUC %.3f on %d members (base rate %.1f%%); %s; %s; "
            "strongest driver: %s."
            % (result["holdout_auc"], result["holdout"],
               100 * result["base_rate"], high_txt, drift,
               result["top_feature"]))
