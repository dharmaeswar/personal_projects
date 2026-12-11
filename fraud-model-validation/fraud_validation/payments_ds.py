"""Payments data-science workflow: data quality, statistical reporting, model.

The end-to-end work of a Data Scientist on a payments platform: take a raw
transaction extract, prove its data quality, clean it with an auditable log,
report segment rates with proper uncertainty (Wilson intervals, two-
proportion z-tests for stakeholder questions), engineer features, and fit and
evaluate a fraud-risk scoring model with a time-based split.

All data is synthetic and seeded. No real payment, merchant, or customer
data is used, and nothing here is a claim about any real institution.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

SEED = 20261211
CHANNELS = ["wallet", "card", "bank_transfer", "pay_later"]
COUNTRIES = ["US", "GB", "DE", "IN", "BR"]
FUNDING = ["balance", "card", "bank", "credit"]


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def generate_payments(n: int = 30_000, seed: int = SEED) -> pd.DataFrame:
    """Seeded synthetic payments extract with injected data-quality issues.

    Fraud probability depends on amount, night hour, cross-border, new
    device, velocity and channel, so the model has real signal. The raw
    extract deliberately carries duplicates, missing amounts, negative
    amounts and impossible hours for the quality gate to catch.
    """
    rng = np.random.default_rng(seed)
    amount = rng.lognormal(mean=3.8, sigma=1.0, size=n)
    hour = rng.integers(0, 24, size=n)
    channel = rng.choice(CHANNELS, size=n, p=[0.45, 0.30, 0.15, 0.10])
    country = rng.choice(COUNTRIES, size=n, p=[0.62, 0.12, 0.10, 0.09, 0.07])
    funding = rng.choice(FUNDING, size=n, p=[0.35, 0.40, 0.18, 0.07])
    device_age_days = rng.exponential(scale=350.0, size=n)
    velocity_24h = rng.poisson(lam=6.0, size=n)
    account_age_days = rng.exponential(scale=800.0, size=n)
    cross_border = rng.binomial(1, 0.14, size=n)
    day = rng.integers(0, 90, size=n)

    night = ((hour < 5) | (hour >= 23)).astype(float)
    new_device = (device_age_days < 30).astype(float)
    logit = (
        -5.6
        + 0.5 * (np.log1p(amount) - np.log1p(amount).mean())
        + 0.8 * night
        + 1.0 * cross_border
        + 0.6 * new_device
        + 0.05 * np.clip(velocity_24h - 6.0, 0, None)
        + 0.4 * (channel == "pay_later")
        - 0.3 * (funding == "balance")
    )
    is_fraud = rng.binomial(1, _sigmoid(logit), size=n)

    df = pd.DataFrame(
        {
            "txn_id": np.arange(n),
            "day": day,
            "amount": np.round(amount, 2),
            "hour": hour,
            "channel": channel,
            "country": country,
            "funding": funding,
            "device_age_days": np.round(device_age_days, 1),
            "velocity_24h": velocity_24h,
            "account_age_days": np.round(account_age_days, 1),
            "cross_border": cross_border,
            "is_fraud": is_fraud,
        }
    )
    # Inject the mess a real extract has (deterministic positions).
    df.loc[df.index[::997], "amount"] = np.nan          # missing amounts
    df.loc[df.index[500::1499], "amount"] = -12.50      # negative amounts
    df.loc[df.index[250::1999], "hour"] = 25            # impossible hours
    dupes = df.iloc[::4999].copy()                      # duplicate txn_ids
    return pd.concat([df, dupes], ignore_index=True)


def data_quality_report(df: pd.DataFrame) -> dict:
    """Counts of each quality issue in the raw extract."""
    return {
        "rows": int(len(df)),
        "duplicate_txn_ids": int(df["txn_id"].duplicated().sum()),
        "missing_amount": int(df["amount"].isna().sum()),
        "negative_amount": int((df["amount"] < 0).sum()),
        "invalid_hour": int(((df["hour"] < 0) | (df["hour"] > 23)).sum()),
        "missing_cells": int(df.isna().sum().sum()),
    }


def clean_payments(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Drop duplicates/invalid rows; return clean frame + auditable log."""
    log = {"rows_in": int(len(df))}
    out = df.drop_duplicates(subset="txn_id", keep="first")
    log["dropped_duplicates"] = log["rows_in"] - int(len(out))
    bad = out["amount"].isna() | (out["amount"] <= 0) | (out["hour"] > 23) | (out["hour"] < 0)
    log["dropped_invalid"] = int(bad.sum())
    out = out.loc[~bad].reset_index(drop=True)
    log["rows_out"] = int(len(out))
    log["nulls_remaining"] = int(out.isna().sum().sum())
    return out, log


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if total == 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def segment_report(df: pd.DataFrame, by: str) -> pd.DataFrame:
    """Fraud rate, volume share and Wilson CI per segment, for reporting."""
    grouped = df.groupby(by)["is_fraud"].agg(["sum", "count"])
    rows = []
    for segment, row in grouped.iterrows():
        lo, hi = wilson_interval(int(row["sum"]), int(row["count"]))
        rows.append(
            {
                "segment": segment,
                "txns": int(row["count"]),
                "volume_share": float(row["count"] / len(df)),
                "fraud_rate": float(row["sum"] / row["count"]),
                "ci_low": lo,
                "ci_high": hi,
            }
        )
    return pd.DataFrame(rows).sort_values("fraud_rate", ascending=False).reset_index(drop=True)


def two_proportion_ztest(a_success: int, a_total: int, b_success: int, b_total: int) -> dict:
    """Pooled two-proportion z-test: is segment A's rate different from B's?"""
    p_a, p_b = a_success / a_total, b_success / b_total
    pooled = (a_success + b_success) / (a_total + b_total)
    se = math.sqrt(pooled * (1 - pooled) * (1 / a_total + 1 / b_total))
    z = (p_a - p_b) / se if se > 0 else 0.0
    p_value = math.erfc(abs(z) / math.sqrt(2))
    return {"rate_a": p_a, "rate_b": p_b, "z": z, "p_value": p_value}


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Model features from cleaned payments; no label leakage."""
    out = pd.DataFrame(index=df.index)
    out["log_amount"] = np.log1p(df["amount"])
    out["is_night"] = ((df["hour"] < 5) | (df["hour"] >= 23)).astype(float)
    out["cross_border"] = df["cross_border"].astype(float)
    out["new_device"] = (df["device_age_days"] < 30).astype(float)
    out["velocity_24h"] = df["velocity_24h"].astype(float)
    out["account_age_log"] = np.log1p(df["account_age_days"])
    for channel in CHANNELS[1:]:
        out[f"channel_{channel}"] = (df["channel"] == channel).astype(float)
    return out


def fit_score_model(df: pd.DataFrame, split_day: int = 63) -> dict:
    """Logistic-regression risk model, time split (train < split_day <= test)."""
    train, test = df[df["day"] < split_day], df[df["day"] >= split_day]
    scaler = StandardScaler().fit(build_features(train))
    model = LogisticRegression(max_iter=1000, class_weight="balanced")
    model.fit(scaler.transform(build_features(train)), train["is_fraud"])
    scores = model.predict_proba(scaler.transform(build_features(test)))[:, 1]
    threshold = float(np.quantile(scores, 0.98))
    flagged = scores >= threshold
    return {
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "test_auc": float(roc_auc_score(test["is_fraud"], scores)),
        "flag_rate": float(flagged.mean()),
        "fraud_capture_at_flag": float(
            test["is_fraud"].to_numpy()[flagged].sum() / max(test["is_fraud"].sum(), 1)
        ),
        "precision_at_flag": float(test["is_fraud"].to_numpy()[flagged].mean()),
    }


def payments_ds_report(n: int = 30_000, seed: int = SEED) -> dict:
    """One-call stakeholder report: quality, segments, test, model."""
    raw = generate_payments(n=n, seed=seed)
    quality = data_quality_report(raw)
    clean, log = clean_payments(raw)
    by_channel = segment_report(clean, "channel")
    top, base = by_channel.iloc[0], by_channel.iloc[-1]
    comparison = two_proportion_ztest(
        int(round(top["fraud_rate"] * top["txns"])), int(top["txns"]),
        int(round(base["fraud_rate"] * base["txns"])), int(base["txns"]),
    )
    return {
        "quality": quality,
        "cleaning_log": log,
        "overall_fraud_rate": float(clean["is_fraud"].mean()),
        "segment_by_channel": by_channel.to_dict("records"),
        "segment_by_country": segment_report(clean, "country").to_dict("records"),
        "top_vs_base_channel": {
            "top": str(top["segment"]), "base": str(base["segment"]), **comparison,
        },
        "model": fit_score_model(clean),
    }
