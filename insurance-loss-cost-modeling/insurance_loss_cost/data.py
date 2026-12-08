"""Synthetic policy and claim data.

Generates a seeded synthetic auto-insurance-style book: one row per
policy-year with rating factors, exposure, claim count and claim
severity. The data-generating process is deliberately simple and fully
documented so every result is reproducible and no real policyholder
data is involved.
"""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

TERRITORIES = ["A", "B", "C", "D"]
DRIVER_AGE_BANDS = ["18-24", "25-34", "35-49", "50-64", "65+"]
VEHICLE_CLASSES = ["sedan", "suv", "truck", "sports"]
CREDIT_TIERS = ["excellent", "good", "fair", "poor"]

# Log-frequency multipliers for the Poisson claim-count process.
_TERRITORY_EFFECT = {"A": -0.30, "B": 0.0, "C": 0.25, "D": 0.60}
_AGE_EFFECT = {"18-24": 0.70, "25-34": 0.20, "35-49": 0.0, "50-64": -0.12, "65+": 0.05}
_VEHICLE_EFFECT = {"sedan": 0.0, "suv": 0.05, "truck": 0.12, "sports": 0.45}
_CREDIT_EFFECT = {"excellent": -0.25, "good": 0.0, "fair": 0.20, "poor": 0.50}

# Log-severity multipliers for the Gamma severity process.
_SEVERITY_TERRITORY = {"A": -0.10, "B": 0.0, "C": 0.08, "D": 0.18}
_SEVERITY_VEHICLE = {"sedan": 0.0, "suv": 0.10, "truck": 0.15, "sports": 0.25}

BASE_FREQUENCY = 0.09  # expected claims per unit of exposure
BASE_SEVERITY = 4200.0  # expected dollars per claim


def generate_policies(n_policies: int = 2400, seed: int = 42) -> pd.DataFrame:
    """Generate one row per policy-year.

    Columns: policy_id, policy_year, territory, driver_age_band,
    vehicle_class, prior_claims, annual_mileage, credit_tier, exposure,
    claim_count, avg_severity, loss_cost. ``loss_cost`` is total incurred
    loss divided by exposure, i.e. the target a pricing model predicts.
    """
    if n_policies <= 0:
        raise ValueError("n_policies must be positive")
    rng = np.random.default_rng(seed)

    years = rng.choice([2023, 2024, 2025], size=n_policies, p=[0.32, 0.33, 0.35])
    territory = rng.choice(TERRITORIES, size=n_policies, p=[0.30, 0.30, 0.25, 0.15])
    age_band = rng.choice(DRIVER_AGE_BANDS, size=n_policies, p=[0.12, 0.25, 0.30, 0.22, 0.11])
    vehicle = rng.choice(VEHICLE_CLASSES, size=n_policies, p=[0.40, 0.30, 0.18, 0.12])
    credit = rng.choice(CREDIT_TIERS, size=n_policies, p=[0.28, 0.34, 0.24, 0.14])
    prior_claims = rng.choice([0, 1, 2], size=n_policies, p=[0.78, 0.17, 0.05])
    mileage = rng.normal(loc=12500.0, scale=3500.0, size=n_policies).clip(3000.0, 30000.0)
    exposure = rng.uniform(0.5, 1.0, size=n_policies)

    log_lambda = (
        np.log(BASE_FREQUENCY)
        + np.array([_TERRITORY_EFFECT[t] for t in territory])
        + np.array([_AGE_EFFECT[a] for a in age_band])
        + np.array([_VEHICLE_EFFECT[v] for v in vehicle])
        + np.array([_CREDIT_EFFECT[c] for c in credit])
        + 0.50 * prior_claims
        + 0.00002 * (mileage - 12500.0)
    )
    claim_count = rng.poisson(lam=exposure * np.exp(log_lambda))

    log_severity_mean = (
        np.log(BASE_SEVERITY)
        + np.array([_SEVERITY_TERRITORY[t] for t in territory])
        + np.array([_SEVERITY_VEHICLE[v] for v in vehicle])
        + 0.12 * prior_claims
    )
    # Gamma shape 2.0: total severity for the policy's claims, then the
    # per-claim average. Policies with no claims have zero severity.
    severity_shape = 2.0
    severity_scale = np.exp(log_severity_mean) / severity_shape
    total_severity = np.where(
        claim_count > 0,
        rng.gamma(shape=severity_shape * np.maximum(claim_count, 1), scale=severity_scale),
        0.0,
    )
    avg_severity = np.where(claim_count > 0, total_severity / np.maximum(claim_count, 1), 0.0)
    total_loss = total_severity
    loss_cost = total_loss / exposure

    return pd.DataFrame(
        {
            "policy_id": [f"P{i:05d}" for i in range(n_policies)],
            "policy_year": years,
            "territory": territory,
            "driver_age_band": age_band,
            "vehicle_class": vehicle,
            "prior_claims": prior_claims,
            "annual_mileage": np.round(mileage, 1),
            "credit_tier": credit,
            "exposure": np.round(exposure, 3),
            "claim_count": claim_count,
            "avg_severity": np.round(avg_severity, 2),
            "loss_cost": np.round(loss_cost, 2),
        }
    )


def dataset_fingerprint(df: pd.DataFrame) -> str:
    """Stable fingerprint of a dataset: columns, row count and seed columns."""
    payload = "|".join(
        [
            ",".join(df.columns),
            str(len(df)),
            str(int(df["claim_count"].sum())),
            str(round(float(df["loss_cost"].sum()), 2)),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
