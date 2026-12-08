"""Tests for the liquidity risk module: GARCH fit, EVT tail, liquidity stress."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from liquidity.liquidity import evt_tail, fit_garch, liquidity_stress, seeded_returns
from margin.portfolio import build_portfolio, stress_losses
from margin.reference import group_margin
from margin.portfolio import intercommodity_credit

ROOT = Path(__file__).resolve().parents[1]


def test_garch_recovers_true_params():
    returns = seeded_returns(days=1000, seed=11)
    fit = fit_garch(returns)
    # Truth: alpha 0.08, beta 0.90. Grid fit should land close.
    assert abs(fit["alpha"] - 0.08) <= 0.05
    assert abs(fit["beta"] - 0.90) <= 0.05
    assert fit["alpha"] + fit["beta"] < 0.99
    assert fit["forecast_daily_vol"] > 0
    assert 0.05 < fit["forecast_annual_vol"] < 0.80


def test_garch_deterministic():
    a = fit_garch(seeded_returns(days=1000, seed=11))
    b = fit_garch(seeded_returns(days=1000, seed=11))
    assert a == b


def test_garch_forecast_tracks_realised_vol():
    returns = seeded_returns(days=1000, seed=11)
    fit = fit_garch(returns)
    realised = (sum(r * r for r in returns) / len(returns)) ** 0.5
    # Forecast daily vol should be within a factor of 2 of realised vol.
    assert 0.5 * realised < fit["forecast_daily_vol"] < 2.0 * realised


def test_evt_ordering():
    losses = [abs(r) * 100000 for r in seeded_returns(days=1000, seed=11)]
    evt = evt_tail(losses, confidence=0.99)
    assert evt["exceedances"] >= 5
    assert evt["tail_index_xi"] > 0
    assert evt["expected_shortfall"] > evt["var"] > 0
    assert evt["var"] > evt["threshold_95"]


def test_evt_rejects_too_few_exceedances():
    with pytest.raises(ValueError):
        evt_tail([1.0, 2.0, 3.0], confidence=0.99)


def test_liquidity_stress_covered_when_resources_exceed_outflow():
    positions = build_portfolio()
    stresses = stress_losses(positions)
    groups: dict[str, list] = {}
    for p in positions:
        groups.setdefault(p.group, []).append(p)
    risks = {g: group_margin(ps)["scanning_risk"] for g, ps in groups.items()}
    som = sum(group_margin(ps)["short_option_minimum"] for ps in groups.values())
    margin = sum(risks.values()) - intercommodity_credit(risks) + som
    result = liquidity_stress(stresses, margin, liquid_resources=1_000_000.0)
    assert result["any_breach"] is False
    assert result["worst_funding_gap"] == 0.0
    assert result["worst_lcr"] > 1.0
    assert len(result["scenarios"]) == 4


def test_liquidity_stress_breach_when_resources_short():
    positions = build_portfolio()
    stresses = stress_losses(positions)
    result = liquidity_stress(stresses, 100000.0, liquid_resources=1000.0)
    assert result["any_breach"] is True
    assert result["worst_funding_gap"] > 0
    assert result["worst_lcr"] < 1.0


def test_liquidity_driver_run_end_to_end(tmp_path):
    out_dir = tmp_path / "output"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "run_liquidity.py"), "--output-dir", str(out_dir)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    report = json.loads((out_dir / "liquidity_report.json").read_text())
    assert report["initial_margin"] > 0
    assert report["garch"]["alpha"] > 0
    assert report["evt_99"]["expected_shortfall_99"] > report["evt_99"]["var_99"]
    assert report["liquidity_stress"]["any_breach"] is False
    assert (out_dir / "liquidity_report.md").exists()
