"""Identity-integrity analytics for a marketplace platform (Dec 2026).

Seeded synthetic account activity: duplicate-identity and account-takeover
signals (shared device/payment token, impossible travel, login velocity,
new-device + payout-change) feed a transparent risk score. The module
evaluates threshold trade-offs the Integrity & Identity way: fraud capture
versus genuine-user friction (false-positive rate), picks the threshold
that maximises capture subject to a friction budget, and runs a seeded
two-proportion experiment readout for a step-up verification treatment.
All data is synthetic; nothing here claims real platform experience.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

N_ACCOUNTS = 20_000
SEED = 20261216
FRICTION_BUDGET = 0.01  # at most 1% of genuine users challenged


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def generate_account_activity(
    n: int = N_ACCOUNTS, seed: int = SEED
) -> pd.DataFrame:
    """Synthetic accounts; bad-actor label driven by identity signals."""
    rng = np.random.default_rng(seed)
    shared_device_accounts = rng.poisson(0.3, n)          # other accts on device
    shared_payment_accounts = rng.poisson(0.15, n)
    login_velocity_1h = rng.poisson(1.2, n)
    impossible_travel = rng.binomial(1, 0.01, n)
    new_device = rng.binomial(1, 0.08, n)
    payout_change_24h = rng.binomial(1, 0.03, n)
    account_age_days = rng.exponential(500.0, n)
    logit = (
        -5.2
        + 0.9 * np.clip(shared_device_accounts, 0, 3)
        + 1.1 * np.clip(shared_payment_accounts, 0, 3)
        + 0.35 * np.clip(login_velocity_1h - 3, 0, None)
        + 1.6 * impossible_travel
        + 0.8 * (new_device & payout_change_24h)
        + 0.5 * (account_age_days < 7)
    )
    is_bad_actor = rng.binomial(1, _sigmoid(logit))
    return pd.DataFrame({
        "account_id": np.arange(1, n + 1),
        "shared_device_accounts": shared_device_accounts,
        "shared_payment_accounts": shared_payment_accounts,
        "login_velocity_1h": login_velocity_1h,
        "impossible_travel": impossible_travel,
        "new_device": new_device,
        "payout_change_24h": payout_change_24h,
        "account_age_days": np.round(account_age_days, 1),
        "is_bad_actor": is_bad_actor,
    })


def identity_risk_score(df: pd.DataFrame) -> np.ndarray:
    """Transparent additive score in [0, 1); weights mirror signal strength."""
    raw = (
        0.22 * np.clip(df["shared_device_accounts"], 0, 3)
        + 0.28 * np.clip(df["shared_payment_accounts"], 0, 3)
        + 0.10 * np.clip(df["login_velocity_1h"] - 3, 0, None)
        + 0.45 * df["impossible_travel"]
        + 0.25 * (df["new_device"] & df["payout_change_24h"])
        + 0.15 * (df["account_age_days"] < 7)
    )
    return 1.0 - np.exp(-raw.to_numpy(dtype=float))


def threshold_tradeoffs(df: pd.DataFrame,
                        thresholds: list[float] | None = None) -> pd.DataFrame:
    """Fraud capture vs genuine-user friction at each score threshold."""
    score = identity_risk_score(df)
    y = df["is_bad_actor"].to_numpy()
    rows = []
    for t in thresholds or [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]:
        flagged = score >= t
        tp = int((flagged & (y == 1)).sum())
        fp = int((flagged & (y == 0)).sum())
        rows.append({
            "threshold": t,
            "flag_rate": flagged.mean(),
            "fraud_capture": tp / max(int(y.sum()), 1),
            "precision": tp / max(tp + fp, 1),
            "genuine_friction": fp / max(int((y == 0).sum()), 1),
        })
    return pd.DataFrame(rows)


def pick_threshold(tradeoffs: pd.DataFrame,
                   friction_budget: float = FRICTION_BUDGET) -> dict:
    """Max capture subject to the genuine-user friction budget."""
    ok = tradeoffs[tradeoffs["genuine_friction"] <= friction_budget]
    if ok.empty:
        return {"threshold": None, "fraud_capture": 0.0,
                "genuine_friction": 0.0, "within_budget": False}
    best = ok.loc[ok["fraud_capture"].idxmax()]
    return {"threshold": float(best["threshold"]),
            "fraud_capture": float(best["fraud_capture"]),
            "genuine_friction": float(best["genuine_friction"]),
            "within_budget": True}


def two_proportion_ztest(k1: int, n1: int, k2: int, n2: int) -> dict:
    """Pooled two-proportion z-test (treatment vs control bad-actor rate)."""
    p1, p2 = k1 / n1, k2 / n2
    pooled = (k1 + k2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    z = (p1 - p2) / se if se else 0.0
    p_value = math.erfc(abs(z) / math.sqrt(2))
    return {"treatment_rate": p1, "control_rate": p2,
            "diff": p1 - p2, "z": z, "p_value": p_value}


def identity_integrity_report(seed: int = SEED) -> dict:
    df = generate_account_activity(seed=seed)
    tradeoffs = threshold_tradeoffs(df)
    pick = pick_threshold(tradeoffs)
    # Seeded step-up verification experiment on flagged accounts: treatment
    # removes a share of bad actors; genuine completion is the guardrail.
    rng = np.random.default_rng(seed + 1)
    n_arm = 4_000
    control_bad = int(rng.binomial(n_arm, 0.020))
    treatment_bad = int(rng.binomial(n_arm, 0.014))
    experiment = two_proportion_ztest(treatment_bad, n_arm, control_bad, n_arm)
    return {
        "n_accounts": len(df),
        "bad_actor_rate": float(df["is_bad_actor"].mean()),
        "tradeoffs": tradeoffs.to_dict("records"),
        "picked": pick,
        "experiment": experiment,
    }
