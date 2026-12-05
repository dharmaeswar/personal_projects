"""Tests for the model validation report (validation_report.py)."""

import json
import os

import pytest

from run_valuation import MATURITIES, YIELDS
from term_structure_mbs import (
    HullWhiteModel,
    Pool,
    fit_nelson_siegel,
    validate_pool,
    write_report,
)


@pytest.fixture(scope="module")
def setup():
    curve, _ = fit_nelson_siegel(MATURITIES, YIELDS, svensson=True)
    pool = Pool(balance=250_000_000, wac=0.060, net_coupon=0.055,
                wam_months=360, psa=100.0)
    model = HullWhiteModel(curve, a=0.10, sigma=0.008)
    return curve, pool, model


def test_oas_roundtrip_reprices_target(setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25)
    rt = result["oas_roundtrip"]
    assert rt["passed"]
    assert rt["error"] < 0.01
    assert 0 < rt["oas_bp"] < 500


def test_hw_calibration_is_exact(setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25)
    assert result["hw_calibration"]["passed"]
    assert result["hw_calibration"]["max_error"] < 1e-6


def test_psa_sensitivity_direction(setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25)
    prices = [row["static_price"] for row in result["sensitivity"]["psa"]]
    assert prices == sorted(prices, reverse=True)
    assert all(90.0 < p < 120.0 for p in prices)


def test_vol_sensitivity_direction(setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25)
    prices = [row["mc_price"] for row in result["sensitivity"]["volatility"]]
    assert prices == sorted(prices, reverse=True)


def test_mc_seed_stability(setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25)
    assert result["mc_stability"]["passed"]
    assert result["mc_stability"]["range"] < 0.50


def test_full_battery_fit_for_use(setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25,
                           forecast_cpr=[0.045, 0.052, 0.058],
                           actual_cpr=[0.047, 0.050, 0.060])
    assert result["failed"] == 0
    assert result["fit_for_use"] is True
    assert result["limitations"]
    assert 0.0 < result["duration"] < 15.0


def test_backtest_failure_is_reported_not_hidden(setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25,
                           forecast_cpr=[0.20, 0.20, 0.20],
                           actual_cpr=[0.05, 0.05, 0.05])
    assert result["fit_for_use"] is False
    assert result["failed"] >= 1
    failed = [f for f in result["findings"] if not f["passed"]]
    assert any("backtest" in f["check"] for f in failed)


def test_report_files_written(tmp_path, setup):
    curve, pool, model = setup
    result = validate_pool(pool, curve, model, target_price=101.25)
    paths = write_report(result, str(tmp_path / "validation_report.txt"))
    text = open(paths["text"], encoding="utf-8").read()
    assert "MODEL VALIDATION REPORT" in text
    assert "FIT FOR USE" in text
    assert "LIMITATIONS" in text
    data = json.load(open(paths["json"], encoding="utf-8"))
    assert data["fit_for_use"] is True
    assert os.path.exists(paths["text"]) and os.path.exists(paths["json"])
