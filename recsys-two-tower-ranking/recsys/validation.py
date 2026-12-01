"""Model-validation checks, in the style of a quantitative model
validation review: data-quality gates, feature drift (PSI), and an
offline/online consistency check.

Nothing here claims a model is production-ready; the checks are
designed to *find* problems (drift, leakage, schema breaks) before a
model ships, and to quarantine bad data with explicit reasons rather
than silently dropping it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .data import SCHEMA


def check_schema(df: pd.DataFrame, schema: dict = SCHEMA) -> list[str]:
    """Return a list of schema violations (empty list = pass)."""
    problems = []
    for col, dtype in schema.items():
        if col not in df.columns:
            problems.append(f"missing column: {col}")
            continue
        if str(df[col].dtype) != dtype:
            problems.append(
                f"column {col}: dtype {df[col].dtype} != expected {dtype}")
    return problems


def data_quality_gates(df: pd.DataFrame) -> dict:
    """Run data-quality gates; return pass/fail per gate plus a
    quarantine frame of bad rows with a ``quarantine_reason`` column.

    Gates:
    * duplicates -- exact duplicate (user, item, timestamp) rows
    * nulls -- missing values in required columns
    * bad price -- price <= 0 or > 1000
    * bad labels -- clicked/purchased outside {0, 1}, or purchase
      without a click (a purchase implies a click in this log)
    """
    reasons: dict[str, pd.Series] = {}
    reasons["duplicate_row"] = df.duplicated(
        subset=["user_id", "item_id", "timestamp"])
    reasons["null_value"] = df[list(SCHEMA)].isna().any(axis=1)
    reasons["bad_price"] = (df["price"] <= 0) | (df["price"] > 1000)
    reasons["bad_label"] = (
        ~df["clicked"].isin([0, 1])
        | ~df["purchased"].isin([0, 1])
        | ((df["purchased"] == 1) & (df["clicked"] == 0))
    )
    quarantine_rows: list[pd.DataFrame] = []
    bad = pd.Series(False, index=df.index)
    for name, mask in reasons.items():
        mask = mask.fillna(False)
        bad |= mask
        if mask.any():
            rows = df[mask].copy()
            rows["quarantine_reason"] = name
            quarantine_rows.append(rows)
    quarantine = (pd.concat(quarantine_rows, ignore_index=True)
                  if quarantine_rows
                  else pd.DataFrame(columns=list(df.columns)
                                    + ["quarantine_reason"]))
    gates = {name: bool(not mask.any()) for name, mask in reasons.items()}
    gates["all_passed"] = bool(not bad.any())
    return {"gates": gates, "n_quarantined": int(bad.sum()),
            "quarantine": quarantine}


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index between two samples of one feature.

    Rule of thumb: PSI < 0.1 stable, 0.1-0.25 moderate shift, > 0.25
    significant drift (action required).
    """
    expected = np.asarray(expected, dtype=float)
    actual = np.asarray(actual, dtype=float)
    quantiles = np.linspace(0, 100, bins + 1)
    breakpoints = np.unique(np.percentile(expected, quantiles))
    if len(breakpoints) < 3:
        return 0.0
    e_perc, _ = np.histogram(expected, bins=breakpoints)
    a_perc, _ = np.histogram(actual, bins=breakpoints)
    e_perc = e_perc / max(e_perc.sum(), 1)
    a_perc = a_perc / max(a_perc.sum(), 1)
    e_perc = np.where(e_perc == 0, 1e-4, e_perc)
    a_perc = np.where(a_perc == 0, 1e-4, a_perc)
    return float(np.sum((a_perc - e_perc) * np.log(a_perc / e_perc)))


def drift_report(reference: pd.DataFrame, current: pd.DataFrame,
                 columns: list[str]) -> pd.DataFrame:
    """PSI per feature between a reference window and a current window."""
    rows = []
    for col in columns:
        value = psi(reference[col].to_numpy(), current[col].to_numpy())
        status = ("stable" if value < 0.1 else
                  "moderate shift" if value < 0.25 else "significant drift")
        rows.append({"feature": col, "psi": round(value, 4), "status": status})
    return pd.DataFrame(rows)


def offline_online_consistency(offline_ctr: float, online_ctr: float,
                               n_online: int, alpha: float = 0.05) -> dict:
    """Check whether the live (online) CTR is consistent with the offline
    estimate, using a binomial confidence interval around the online
    rate. A large gap usually means a serving bug, a feature mismatch,
    or a population change -- not a better model.
    """
    from scipy import stats

    se = np.sqrt(online_ctr * (1 - online_ctr) / max(n_online, 1))
    z = float(stats.norm.ppf(1 - alpha / 2))
    low, high = online_ctr - z * se, online_ctr + z * se
    consistent = bool(low <= offline_ctr <= high)
    return {
        "offline_ctr": float(offline_ctr),
        "online_ctr": float(online_ctr),
        "online_ci": (round(float(low), 4), round(float(high), 4)),
        "gap": round(float(online_ctr - offline_ctr), 4),
        "consistent": consistent,
        "verdict": ("consistent" if consistent else
                    "INCONSISTENT -- investigate serving / feature parity"),
    }
