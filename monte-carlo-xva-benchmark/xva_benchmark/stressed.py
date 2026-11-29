"""Stressed exposure: counterparty exposure under stressed market conditions.

A stressed run re-simulates the same portfolio with the same random draws
(the same RNG stream, so baseline and stressed paths are directly
comparable) but with stressed parameters:

  * volatility scaled up by ``volatility_multiplier`` (stressed market
    moves widen the exposure distribution and lift PFE);
  * the counterparty hazard rate scaled up by ``hazard_rate_multiplier``
    (stressed credit conditions raise default probabilities and CVA);
  * PFE read at a deeper tail quantile (default 99% vs the 97.5% baseline).

The module also compares a stressed profile against its baseline and
reports uplift ratios, so a reviewer can see exactly how much headroom
the stressed calibration adds — the same comparison a counterparty-risk
team runs when it refreshes a stressed-exposure methodology.

Conventions match ``exposure.py`` / ``xva.py`` (see METHODS.md section 2.5):
discounted exposure E(t) = exp(-r t) * max(V(t), 0); EE is the path mean,
PFE the configured quantile, EPE the trapezoidal time-average of EE.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np

from .config import SimulationConfig, XVAConfig
from .exposure import ExposureProfile, compute_exposure
from .portfolio import portfolio_values, position_from_dict, position_to_dict
from .simulation import simulate_gbm, time_grid
from .xva import xva_totals


@dataclass(frozen=True)
class StressedConfig:
    """Stressed-calibration parameters for a counterparty exposure run."""

    volatility_multiplier: float = 1.5   # stressed vol = baseline vol x 1.5
    hazard_rate_multiplier: float = 2.0  # stressed hazard = baseline x 2.0
    pfe_quantile: float = 0.99           # stressed PFE tail (vs 0.975 base)

    def __post_init__(self) -> None:
        if self.volatility_multiplier <= 0.0:
            raise ValueError("volatility_multiplier must be positive")
        if self.hazard_rate_multiplier <= 0.0:
            raise ValueError("hazard_rate_multiplier must be positive")
        if not 0.0 < self.pfe_quantile < 1.0:
            raise ValueError("pfe_quantile must lie strictly between 0 and 1")


def run_stressed_asset(asset: dict, sim_cfg: SimulationConfig,
                       xva_cfg: XVAConfig, stressed_cfg: StressedConfig,
                       positions: List[dict], seed) -> dict:
    """Re-simulate one asset class (netting set) under stressed parameters.

    Uses the same RNG seed as the baseline run, so the same standard-normal
    draws drive both runs and the baseline/stressed comparison is clean.
    """
    times = time_grid(sim_cfg.horizon_years, sim_cfg.n_steps)
    rng = np.random.default_rng(seed)
    spots = simulate_gbm(asset["spot"],
                         asset["volatility"] * stressed_cfg.volatility_multiplier,
                         sim_cfg.risk_free_rate, times, sim_cfg.n_paths, rng)
    pos = [position_from_dict(p) for p in positions]
    values = portfolio_values(pos, spots, times, sim_cfg.risk_free_rate,
                              asset["volatility"] * stressed_cfg.volatility_multiplier)
    profile = compute_exposure(values, times, sim_cfg.risk_free_rate,
                               stressed_cfg.pfe_quantile)
    stressed_xva = XVAConfig(
        hazard_rate=xva_cfg.hazard_rate * stressed_cfg.hazard_rate_multiplier,
        lgd=xva_cfg.lgd,
        funding_spread=xva_cfg.funding_spread,
        capital_fraction=xva_cfg.capital_fraction,
        cost_of_capital=xva_cfg.cost_of_capital,
        pfe_quantile=stressed_cfg.pfe_quantile,
        tolerance=xva_cfg.tolerance,
    )
    totals = xva_totals(profile, stressed_xva)
    return {
        "asset": asset["name"],
        "times": [float(t) for t in profile.times],
        "ee_profile": [float(v) for v in profile.ee],
        "pfe_profile": [float(v) for v in profile.pfe],
        "epe": float(profile.epe),
        "max_pfe": float(profile.pfe.max()),
        **totals,
        "total_xva": float(totals["cva"] + totals["fva"] + totals["kva"]),
    }


def compare_profiles(baseline: ExposureProfile,
                     stressed: ExposureProfile) -> Dict[str, float]:
    """Uplift ratios of a stressed profile over its baseline.

    Ratios above 1.0 mean the stressed calibration adds headroom; the
    worst-bucket PFE ratio shows where the stress bites hardest.
    """
    ee = np.asarray(baseline.ee, dtype=float)
    see = np.asarray(stressed.ee, dtype=float)
    pfe = np.asarray(baseline.pfe, dtype=float)
    spfe = np.asarray(stressed.pfe, dtype=float)
    base_epe = float(baseline.epe)
    stressed_epe = float(stressed.epe)
    pfe_ratio = np.where(pfe > 0.0, spfe / np.where(pfe > 0.0, pfe, 1.0), 1.0)
    return {
        "epe_uplift": stressed_epe / base_epe if base_epe > 0.0 else 1.0,
        "max_pfe_uplift": float(spfe.max() / pfe.max()) if pfe.max() > 0.0 else 1.0,
        "mean_pfe_uplift": float(pfe_ratio.mean()),
        "worst_bucket_pfe_uplift": float(pfe_ratio.max()),
        "worst_bucket_index": int(pfe_ratio.argmax()),
    }


def stressed_summary(baseline_results: Dict[str, dict],
                     stressed_results: Dict[str, dict]) -> List[Dict[str, float]]:
    """Per-asset-class baseline-vs-stressed comparison rows."""
    rows = []
    for name, base in baseline_results.items():
        stressed = stressed_results[name]
        base_cva = float(base["cva"])
        rows.append({
            "asset": name,
            "baseline_epe": float(base["epe"]),
            "stressed_epe": float(stressed["epe"]),
            "epe_uplift": float(stressed["epe"] / base["epe"]) if base["epe"] > 0 else 1.0,
            "baseline_max_pfe": float(max(base["pfe_profile"])),
            "stressed_max_pfe": float(stressed["max_pfe"]),
            "max_pfe_uplift": (float(stressed["max_pfe"] / max(base["pfe_profile"]))
                               if max(base["pfe_profile"]) > 0 else 1.0),
            "baseline_cva": base_cva,
            "stressed_cva": float(stressed["cva"]),
            "cva_uplift": float(stressed["cva"] / base_cva) if base_cva > 0 else 1.0,
        })
    return rows
