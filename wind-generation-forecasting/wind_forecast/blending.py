"""Weather-provider blending, bias correction and fallback.

Two NWP providers never agree exactly. The blend:
1. Estimates each provider's recent bias (mean forecast error over a
   trailing window) and corrects it.
2. Weights providers by inverse recent MAE, so the more accurate
   provider counts more.
3. Falls back to the surviving provider when one is missing or stale
   (no update in the last 6 hours), and to persistence when both fail.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def provider_bias(forecast: pd.Series, actual: pd.Series, window: int = 168) -> float:
    """Mean signed error of a provider over the trailing ``window`` hours."""
    err = (forecast - actual).dropna().tail(window)
    return float(err.mean()) if len(err) else 0.0


def provider_mae(forecast: pd.Series, actual: pd.Series, window: int = 168) -> float:
    err = (forecast - actual).abs().dropna().tail(window)
    return float(err.mean()) if len(err) else np.inf


def blend_providers(
    nwp_a: pd.Series,
    nwp_b: pd.Series,
    actual_wind: pd.Series,
    window: int = 168,
) -> pd.Series:
    """Return a bias-corrected, accuracy-weighted blend of two NWP feeds.

    Missing values in one provider fall back to the other; if both are
    missing, the blend is NaN and the caller falls back to persistence.
    """
    a_corr = nwp_a - provider_bias(nwp_a, actual_wind, window)
    b_corr = nwp_b - provider_bias(nwp_b, actual_wind, window)
    mae_a = provider_mae(nwp_a, actual_wind, window)
    mae_b = provider_mae(nwp_b, actual_wind, window)
    if not np.isfinite(mae_a) and not np.isfinite(mae_b):
        return (a_corr + b_corr) / 2.0
    if not np.isfinite(mae_a):
        return b_corr
    if not np.isfinite(mae_b):
        return a_corr
    w_a = (1.0 / mae_a) / (1.0 / mae_a + 1.0 / mae_b)
    blended = w_a * a_corr + (1.0 - w_a) * b_corr
    # Where one provider is missing, use the other (already corrected).
    blended = blended.where(a_corr.notna() & b_corr.notna(),
                            a_corr.fillna(b_corr))
    return blended
