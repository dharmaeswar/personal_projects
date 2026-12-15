"""Behavioral marketing analytics & customer insights (added Dec 15, 2026).

Built for Thermo Fisher Scientific's Data Scientist III, Behavioral
Marketing Analytics & Customer Insights posting (R-01359096, Carlsbad CA):
ETL quality gate over customer-behavior events, behavioral segmentation,
a scikit-learn conversion-propensity model with calibration, a randomized
content experiment read-out (hypothesis test), and dashboard-ready summary
tables (the tables a Power BI / Tableau dashboard would consume).

All data is synthetic and seeded. Conversion is generated from a known
logistic rule and the experiment lift is planted, so every estimate can be
checked against a known answer. This is a methods demo, not production
marketing data, not a Spark/Databricks cluster run, and not a claim of
life-sciences marketing experience. Aggregation is partition-style
(group-by segment/channel/week) in pandas, mirroring the shape of a
Spark/Databricks batch job without claiming one ran.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

FEATURES = ["sessions", "content_views", "webinar_attended", "quote_requests",
            "days_since_visit", "email_clicks", "account_tenure_months"]
SEGMENTS = ["research_intensive", "quote_ready", "content_engaged", "dormant"]


def make_customers(n: int = 6000, seed: int = 42) -> pd.DataFrame:
    """Seeded synthetic lab-customer behavior with a known conversion rule."""
    rng = np.random.default_rng(seed)
    segment = rng.choice(SEGMENTS, size=n, p=[0.30, 0.25, 0.25, 0.20])
    base = {
        "research_intensive": [18, 14, 0.6, 1.0, 4, 6, 36],
        "quote_ready": [10, 6, 0.3, 3.0, 3, 4, 24],
        "content_engaged": [8, 16, 0.8, 0.4, 7, 10, 18],
        "dormant": [2, 1, 0.05, 0.05, 45, 0.5, 8],
    }
    rows = np.array([base[s] for s in segment], dtype=float)
    noise = rng.normal(0, [4, 4, 0.25, 0.8, 5, 3, 10], size=(n, len(FEATURES)))
    X = np.clip(rows + noise, 0, None)
    df = pd.DataFrame(X, columns=FEATURES)
    df["webinar_attended"] = (df["webinar_attended"] > 0.5).astype(int)
    df["segment"] = segment
    df["channel"] = rng.choice(["paid_search", "email", "organic", "events"],
                                size=n, p=[0.35, 0.30, 0.25, 0.10])
    df["week"] = rng.integers(1, 13, n)
    # Known conversion rule: intent signals up, recency gap down.
    logit = (-3.4 + 0.05 * df["sessions"] + 0.04 * df["content_views"]
             + 0.55 * df["webinar_attended"] + 0.65 * df["quote_requests"]
             - 0.03 * df["days_since_visit"] + 0.05 * df["email_clicks"])
    prob = 1.0 / (1.0 + np.exp(-logit))
    df["converted"] = (rng.random(n) < prob).astype(int)
    df["customer_id"] = np.arange(n)
    return df


def etl_quality_gate(df: pd.DataFrame) -> dict:
    """ETL gate: schema, ranges, duplicate keys; bad rows quarantined."""
    reasons = pd.Series("", index=df.index)
    reasons[df["customer_id"].duplicated(keep=False)] += "duplicate_key;"
    for col in FEATURES:
        reasons[df[col].isna() | (df[col] < 0)] += f"bad_{col};"
    reasons[~df["segment"].isin(SEGMENTS)] += "unknown_segment;"
    bad = reasons != ""
    return {"clean": df[~bad].copy(), "quarantined": int(bad.sum()),
            "reasons": reasons[bad].value_counts().to_dict()}


def segment_insights(df: pd.DataFrame) -> pd.DataFrame:
    """Dashboard-ready segment table with Wilson intervals on conversion."""
    out = []
    for seg, g in df.groupby("segment"):
        n, k = len(g), int(g["converted"].sum())
        p = k / n
        z = 1.959964
        denom = 1 + z * z / n
        centre = (p + z * z / (2 * n)) / denom
        half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
        out.append({"segment": seg, "customers": n, "conversion_rate": round(p, 4),
                    "ci_low": round(centre - half, 4),
                    "ci_high": round(centre + half, 4),
                    "mean_sessions": round(float(g["sessions"].mean()), 2),
                    "mean_quote_requests": round(float(g["quote_requests"].mean()), 2)})
    return pd.DataFrame(out).sort_values("conversion_rate", ascending=False)


def propensity_model(df: pd.DataFrame, seed: int = 42) -> dict:
    """Scikit-learn logistic propensity model, held-out AUC + calibration."""
    X, y = df[FEATURES].values, df["converted"].values
    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.25, stratify=y, random_state=seed)
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    model.fit(X_tr, y_tr)
    pred = model.predict_proba(X_te)[:, 1]
    bands = pd.qcut(pred, 5, duplicates="drop")
    calib = pd.DataFrame({"pred": pred, "y": y_te, "band": bands}).groupby(
        "band", observed=True).agg(predicted=("pred", "mean"),
                                   observed=("y", "mean"), n=("y", "size"))
    coefs = dict(zip(FEATURES, model[-1].coef_[0].round(3)))
    return {"held_out_auc": float(roc_auc_score(y_te, pred)),
            "calibration": calib.round(3), "coefficients": coefs,
            "top_decile_lift": float(
                y_te[pred >= np.quantile(pred, 0.9)].mean() / y_te.mean())}


def content_experiment(n: int = 8000, seed: int = 7,
                       planted_lift: float = 0.04) -> dict:
    """Randomized personalized-content experiment: two-proportion z-test."""
    rng = np.random.default_rng(seed)
    arm = rng.integers(0, 2, n)
    base = 0.16
    converted = (rng.random(n) < base + planted_lift * arm).astype(int)
    a, b = converted[arm == 0], converted[arm == 1]
    p_pool = converted.mean()
    se = math.sqrt(p_pool * (1 - p_pool) * (1 / len(a) + 1 / len(b)))
    z = (b.mean() - a.mean()) / se
    p_value = float(2 * (1 - stats.norm.cdf(abs(z))))
    return {"n_control": int(len(a)), "n_treatment": int(len(b)),
            "control_rate": float(a.mean()), "treatment_rate": float(b.mean()),
            "lift_pp": float((b.mean() - a.mean()) * 100),
            "z": float(z), "p_value": p_value,
            "decision": "SHIP" if p_value < 0.05 and b.mean() > a.mean() else "HOLD"}


def dashboard_tables(df: pd.DataFrame) -> dict:
    """Partition-style weekly channel aggregates for BI dashboards."""
    weekly = (df.groupby(["week", "channel"])
              .agg(customers=("customer_id", "count"),
                   conversions=("converted", "sum"),
                   mean_sessions=("sessions", "mean"))
              .reset_index())
    weekly["conversion_rate"] = (weekly["conversions"] / weekly["customers"]).round(4)
    reconciled = int(weekly["customers"].sum()) == len(df)
    return {"weekly_channel": weekly, "reconciled_to_source": reconciled}


def stakeholder_summary(df: pd.DataFrame) -> list[str]:
    """Plain-language lines built only from computed results."""
    seg = segment_insights(df)
    top, bottom = seg.iloc[0], seg.iloc[-1]
    exp = content_experiment()
    return [
        f"{top['segment']} customers convert at {top['conversion_rate']:.1%} "
        f"versus {bottom['conversion_rate']:.1%} for {bottom['segment']} "
        f"(n={int(top['customers'])} vs {int(bottom['customers'])}).",
        f"Personalized content lifted conversion by {exp['lift_pp']:.1f} points "
        f"(p={exp['p_value']:.3f}); decision: {exp['decision']}.",
    ]


def run(seed: int = 42) -> dict:
    df = make_customers(seed=seed)
    gate = etl_quality_gate(df)
    clean = gate["clean"]
    return {"gate": {k: v for k, v in gate.items() if k != "clean"},
            "segments": segment_insights(clean),
            "model": propensity_model(clean, seed=seed),
            "experiment": content_experiment(),
            "dashboard": dashboard_tables(clean),
            "summary": stakeholder_summary(clean)}


if __name__ == "__main__":
    r = run()
    print("gate:", r["gate"])
    print(r["segments"].to_string(index=False))
    print("AUC:", round(r["model"]["held_out_auc"], 3),
          "top-decile lift:", round(r["model"]["top_decile_lift"], 2))
    print("experiment:", {k: (round(v, 4) if isinstance(v, float) else v)
                          for k, v in r["experiment"].items()})
    for line in r["summary"]:
        print("-", line)
