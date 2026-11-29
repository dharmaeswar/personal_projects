"""Stressed exposure: same draws, stressed parameters, honest uplifts."""

import numpy as np
import pytest

from xva_benchmark.config import SimulationConfig, XVAConfig, default_asset_classes
from xva_benchmark.exposure import ExposureProfile, compute_exposure
from xva_benchmark.portfolio import default_portfolio, position_to_dict
from xva_benchmark.runner import _run_asset_class
from xva_benchmark.stressed import (StressedConfig, compare_profiles,
                                    run_stressed_asset, stressed_summary)


def _baseline_and_stressed(seed=42):
    sim_cfg = SimulationConfig(n_paths=5_000, n_steps=20, horizon_years=5.0,
                               seed=seed, parallel=False)
    xva_cfg = XVAConfig()
    assets = default_asset_classes()
    portfolio = default_portfolio(assets, sim_cfg.horizon_years)
    seed_sequence = np.random.SeedSequence(sim_cfg.seed)
    child_seeds = seed_sequence.spawn(len(assets))
    stressed_cfg = StressedConfig()
    base, stressed = {}, {}
    for asset, child in zip(assets, child_seeds):
        payload = {
            "asset": {"name": asset.name, "spot": asset.spot,
                      "volatility": asset.volatility},
            "simulation": vars(sim_cfg),
            "xva": vars(xva_cfg),
            "positions": [position_to_dict(p) for p in portfolio[asset.name]],
            "seed": child,
        }
        base[asset.name] = _run_asset_class(payload)
        stressed[asset.name] = run_stressed_asset(
            payload["asset"], sim_cfg, xva_cfg, stressed_cfg,
            payload["positions"], child)
    return base, stressed


def test_stressed_config_rejects_bad_inputs():
    with pytest.raises(ValueError):
        StressedConfig(volatility_multiplier=0.0)
    with pytest.raises(ValueError):
        StressedConfig(hazard_rate_multiplier=-1.0)
    with pytest.raises(ValueError):
        StressedConfig(pfe_quantile=1.0)
    with pytest.raises(ValueError):
        StressedConfig(pfe_quantile=0.0)


def test_neutral_stress_reproduces_baseline():
    """Multipliers of 1.0 and the baseline quantile must reproduce the run."""
    sim_cfg = SimulationConfig(n_paths=2_000, n_steps=10, horizon_years=5.0,
                               seed=7, parallel=False)
    xva_cfg = XVAConfig()
    assets = default_asset_classes()
    portfolio = default_portfolio(assets, sim_cfg.horizon_years)
    neutral = StressedConfig(volatility_multiplier=1.0,
                             hazard_rate_multiplier=1.0, pfe_quantile=0.975)
    seed_sequence = np.random.SeedSequence(sim_cfg.seed)
    child_seeds = seed_sequence.spawn(len(assets))
    for asset, child in zip(assets, child_seeds):
        payload = {
            "asset": {"name": asset.name, "spot": asset.spot,
                      "volatility": asset.volatility},
            "simulation": vars(sim_cfg),
            "xva": vars(xva_cfg),
            "positions": [position_to_dict(p) for p in portfolio[asset.name]],
            "seed": child,
        }
        base = _run_asset_class(payload)
        stressed = run_stressed_asset(payload["asset"], sim_cfg, xva_cfg,
                                      neutral, payload["positions"], child)
        assert np.allclose(stressed["ee_profile"], base["ee_profile"])
        assert np.allclose(stressed["pfe_profile"], base["pfe_profile"])
        assert stressed["cva"] == pytest.approx(base["cva"])


def test_stressed_exposure_exceeds_baseline():
    base, stressed = _baseline_and_stressed()
    for name in base:
        assert stressed[name]["epe"] > base[name]["epe"]
        assert stressed[name]["max_pfe"] > max(base[name]["pfe_profile"])
        assert stressed[name]["cva"] > base[name]["cva"]
        assert stressed[name]["total_xva"] > base[name]["total_xva"]


def test_stressed_pfe_tail_is_deeper():
    base, stressed = _baseline_and_stressed()
    for name in base:
        # 99% stressed PFE must sit at or above the 97.5% baseline PFE bucket
        # by bucket, since both the tail and the volatility are stressed.
        assert np.all(np.asarray(stressed[name]["pfe_profile"])
                      >= np.asarray(base[name]["pfe_profile"]) * 0.999)


def test_compare_profiles_uplifts_above_one():
    times = np.linspace(0.0, 5.0, 6)
    rng = np.random.default_rng(1)
    values = rng.normal(10.0, 30.0, size=(2_000, 6))
    base = compute_exposure(values, times, 0.03, pfe_quantile=0.975)
    stressed = compute_exposure(values * 1.5, times, 0.03, pfe_quantile=0.99)
    comp = compare_profiles(base, stressed)
    assert comp["epe_uplift"] > 1.0
    assert comp["max_pfe_uplift"] > 1.0
    assert comp["worst_bucket_pfe_uplift"] >= comp["mean_pfe_uplift"] >= 1.0
    assert 0 <= comp["worst_bucket_index"] < len(times)


def test_compare_profiles_identical_is_one():
    times = np.linspace(0.0, 5.0, 6)
    rng = np.random.default_rng(2)
    values = rng.normal(10.0, 30.0, size=(2_000, 6))
    profile = compute_exposure(values, times, 0.03)
    comp = compare_profiles(profile, profile)
    assert comp["epe_uplift"] == pytest.approx(1.0)
    assert comp["max_pfe_uplift"] == pytest.approx(1.0)


def test_stressed_summary_rows_are_consistent():
    base, stressed = _baseline_and_stressed()
    rows = stressed_summary(base, stressed)
    assert len(rows) == 3
    for row in rows:
        assert row["epe_uplift"] > 1.0
        assert row["cva_uplift"] > 1.0
        assert row["max_pfe_uplift"] > 1.0
        assert row["stressed_epe"] == pytest.approx(
            row["baseline_epe"] * row["epe_uplift"])
