"""Prepayment-model tuning: fit the PSA speed (and check the incentive
response) against observed prepayment speeds.

A desk quant re-tunes the prepayment model as realised speeds arrive: the
model's PSA is the single speed that best reproduces the observed monthly
CPRs, found here by a deterministic grid search minimising squared error
between the model monthly CPR (PSA base speed times the refinancing
incentive multiplier) and the observed CPRs.  The fit reports RMSE so the
tuning quality is visible instead of hidden behind a point estimate.

Scope note: the observed CPRs here are illustrative inputs.  The module
fits the model's own PSA parametrisation; it does not estimate a new
prepayment model from loan-level data.
"""

from __future__ import annotations

import numpy as np

from .prepayment import monthly_cpr

DEFAULT_PSA_GRID = np.arange(25.0, 601.0, 5.0)


def model_cprs(months, wac: float, mortgage_rates, psa: float) -> np.ndarray:
    """Model monthly CPRs for the given months, WAC and mortgage rates."""
    months = np.asarray(months, dtype=int)
    mortgage_rates = np.asarray(mortgage_rates, dtype=float)
    if months.shape != mortgage_rates.shape:
        raise ValueError("months and mortgage_rates must have the same shape")
    if len(months) == 0:
        raise ValueError("at least one observation is required")
    return np.array(
        [monthly_cpr(int(m), wac, float(r), float(psa)) for m, r in zip(months, mortgage_rates)]
    )


def fit_psa(months, observed_cpr, wac: float, mortgage_rates,
            psa_grid=None) -> dict:
    """Fit the PSA speed that best reproduces observed monthly CPRs.

    Returns the best PSA on the grid, the RMSE at that PSA, the RMSE at
    100 PSA for comparison, and the number of observations.  The grid
    default is 25-600 PSA in steps of 5.
    """
    months = np.asarray(months, dtype=int)
    observed = np.asarray(observed_cpr, dtype=float)
    mortgage_rates = np.asarray(mortgage_rates, dtype=float)
    if not (len(months) == len(observed) == len(mortgage_rates)):
        raise ValueError("months, observed_cpr and mortgage_rates must align")
    if len(months) == 0:
        raise ValueError("at least one observation is required")
    if np.any(observed < 0) or np.any(observed >= 1):
        raise ValueError("observed CPRs must be in [0, 1)")
    grid = DEFAULT_PSA_GRID if psa_grid is None else np.asarray(psa_grid, dtype=float)
    if len(grid) == 0 or np.any(grid <= 0):
        raise ValueError("psa_grid must be non-empty with positive speeds")

    errors = []
    for psa in grid:
        pred = model_cprs(months, wac, mortgage_rates, float(psa))
        errors.append(float(np.sqrt(np.mean((pred - observed) ** 2))))
    errors = np.array(errors)
    best_idx = int(np.argmin(errors))
    base_pred = model_cprs(months, wac, mortgage_rates, 100.0)
    base_rmse = float(np.sqrt(np.mean((base_pred - observed) ** 2)))
    return {
        "psa": float(grid[best_idx]),
        "rmse": float(errors[best_idx]),
        "rmse_at_100_psa": base_rmse,
        "n_obs": int(len(months)),
    }
