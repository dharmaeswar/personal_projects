"""Customer segmentation + predictive classification (added Dec 11, 2026).

Built for Deloitte's AI and Data Science Engineer II posting (req 354500,
Advertising, Marketing & Commerce): exploratory data analysis, clustering,
sampling, feature transformation, and predictive modeling, with logistic
regression and boosted-tree classification compared on held-out data.

All data is synthetic and seeded. Four planted customer segments differ in
channel mix, engagement, and spend; conversion is generated from a known
logistic rule so model quality can be checked against a known answer.
This is a methods demo, not a claim of real marketing experience.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

FEATURES = ["sessions", "emails_opened", "ads_clicked", "days_since_visit",
            "avg_order_value", "tenure_months"]
SEGMENT_CENTERS = np.array([
    [22.0, 14.0, 9.0, 3.0, 180.0, 30.0],    # loyal high-value
    [12.0, 6.0, 12.0, 6.0, 90.0, 14.0],     # ad-driven browsers
    [6.0, 16.0, 2.0, 9.0, 70.0, 20.0],      # email-engaged
    [3.0, 2.0, 1.0, 28.0, 45.0, 5.0],       # dormant
])


def make_customers(n: int = 4000, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    true_segment = rng.integers(0, 4, n)
    scales = np.array([5.0, 4.0, 3.0, 6.0, 35.0, 8.0])
    X = SEGMENT_CENTERS[true_segment] + rng.normal(0, scales, (n, len(FEATURES)))
    X = np.clip(X, 0.1, None)
    df = pd.DataFrame(X, columns=FEATURES)
    df["true_segment"] = true_segment
    # Known conversion rule: engagement and value up, recency gap down.
    logit = (-3.2 + 0.06 * df["sessions"] + 0.05 * df["emails_opened"]
             + 0.07 * df["ads_clicked"] - 0.05 * df["days_since_visit"]
             + 0.006 * df["avg_order_value"])
    prob = 1.0 / (1.0 + np.exp(-logit))
    df["converted"] = (rng.random(n) < prob).astype(int)
    return df


def eda_summary(df: pd.DataFrame) -> dict:
    """Exploratory pass: conversion rate, skew flags, per-feature lift."""
    corr = {c: float(np.corrcoef(df[c], df["converted"])[0, 1]) for c in FEATURES}
    return {
        "n": len(df),
        "conversion_rate": float(df["converted"].mean()),
        "skewed_features": [c for c in FEATURES if abs(float(df[c].skew())) > 1.0],
        "point_biserial_corr": corr,
        "strongest_signal": max(corr, key=lambda c: abs(corr[c])),
    }


def transform_features(df: pd.DataFrame) -> np.ndarray:
    """Feature transformation: log1p on skewed counts, then standardise."""
    X = df[FEATURES].copy()
    for c in ["sessions", "emails_opened", "ads_clicked", "avg_order_value"]:
        X[c] = np.log1p(X[c])
    return StandardScaler().fit_transform(X)


def segment_customers(df: pd.DataFrame, k: int = 4, seed: int = 42) -> dict:
    """K-means clustering on transformed features + segment profiles."""
    Z = transform_features(df)
    labels = KMeans(n_clusters=k, n_init=10, random_state=seed).fit_predict(Z)
    out = df.assign(cluster=labels)
    profiles = out.groupby("cluster").agg(
        size=("converted", "size"),
        conversion_rate=("converted", "mean"),
        sessions=("sessions", "mean"),
        avg_order_value=("avg_order_value", "mean"),
        days_since_visit=("days_since_visit", "mean"),
    ).round(3)
    # Purity: share of each cluster belonging to its majority planted segment.
    purity = float(out.groupby("cluster")["true_segment"]
                   .agg(lambda s: s.value_counts(normalize=True).iloc[0]).mean())
    return {"labels": labels, "profiles": profiles, "mean_purity": purity}


def predictive_models(df: pd.DataFrame, seed: int = 42) -> dict:
    """Stratified sampling split; logistic regression vs boosted trees."""
    X = df[FEATURES].values
    y = df["converted"].values
    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.25, stratify=y, random_state=seed)
    models = {
        "logistic_regression": make_pipeline(
            StandardScaler(), LogisticRegression(max_iter=1000)),
        "gradient_boosting": HistGradientBoostingClassifier(random_state=seed),
    }
    results = {}
    for name, model in models.items():
        model.fit(X_tr, y_tr)
        results[name] = float(roc_auc_score(y_te, model.predict_proba(X_te)[:, 1]))
    return {"held_out_auc": results,
            "train_rate": float(y_tr.mean()), "test_rate": float(y_te.mean()),
            "best_model": max(results, key=results.get)}


def run(seed: int = 42) -> dict:
    df = make_customers(seed=seed)
    return {"eda": eda_summary(df),
            "segmentation": segment_customers(df, seed=seed),
            "models": predictive_models(df, seed=seed)}


if __name__ == "__main__":
    r = run()
    print("EDA:", r["eda"])
    print(r["segmentation"]["profiles"])
    print("mean cluster purity:", round(r["segmentation"]["mean_purity"], 3))
    print("models:", r["models"])
