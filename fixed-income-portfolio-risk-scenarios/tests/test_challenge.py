"""Tests for the independent risk-oversight challenge module."""

import os

import pytest

from fi_risk import (Portfolio, bootstrap_curve, load_portfolio,
                     run_scenarios)
from fi_risk.challenge import (DEFAULT_LIMITS, challenge_summary,
                               check_limits, deep_dive)

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TENORS = [0.5, 1, 2, 3, 5, 7, 10, 20, 30]
PAR_YIELDS = [0.0380, 0.0390, 0.0395, 0.0400, 0.0410, 0.0420, 0.0430,
              0.0450, 0.0460]


@pytest.fixture(scope="module")
def curve():
    return bootstrap_curve(TENORS, PAR_YIELDS)


@pytest.fixture(scope="module")
def portfolio():
    return Portfolio(load_portfolio(os.path.join(HERE, "data",
                                                "portfolio.csv")))


@pytest.fixture(scope="module")
def scenarios(portfolio, curve):
    return run_scenarios(portfolio, curve)


def test_four_findings_with_known_statuses(portfolio, curve, scenarios):
    findings = check_limits(portfolio, curve, scenarios)
    assert len(findings) == 4
    by_check = {f["check"]: f["status"] for f in findings}
    # Seeded book: duration 9.10y breaches the 4-8y band.
    assert by_check["Portfolio duration within band"] == "BREACH"
    # DV01 $82,425 sits below the $100,000 cap.
    assert by_check["DV01 below cap"] == "PASS"
    # Treasury at 39.7% is within 5% of the 40% cap: a watch, not a pass.
    assert by_check["Largest sector weight below cap"] == "WATCH"
    # Worst scenario loss $7.65mm is within 5% of the $8mm cap: a watch.
    assert by_check["Worst scenario loss below cap"] == "WATCH"


def test_tight_limits_turn_passes_into_breaches(portfolio, curve,
                                                scenarios):
    findings = check_limits(portfolio, curve, scenarios, limits={
        "dv01_max": 10_000.0, "worst_scenario_loss_max": 1_000_000.0})
    by_check = {f["check"]: f["status"] for f in findings}
    assert by_check["DV01 below cap"] == "BREACH"
    assert by_check["Worst scenario loss below cap"] == "BREACH"


def test_deep_dive_names_worst_scenario(portfolio, curve, scenarios):
    dive = deep_dive(portfolio, curve, scenarios)
    assert dive["worst_scenario"] == "Parallel +100bp"
    assert dive["worst_scenario_pnl"] < 0
    assert dive["top_dv01_sector"] == "Agency MBS"
    assert dive["duration"] == pytest.approx(9.10, abs=0.05)


def test_summary_counts_breaches_and_watches(portfolio, curve,
                                             scenarios):
    text = challenge_summary(portfolio, curve, scenarios)
    assert "1 breach(es), 2 watch(es)" in text
    assert "Parallel +100bp" in text
    assert "Agency MBS" in text


def test_default_limits_are_sane():
    assert DEFAULT_LIMITS["duration_min"] < DEFAULT_LIMITS["duration_max"]
    assert DEFAULT_LIMITS["dv01_max"] > 0
    assert 0 < DEFAULT_LIMITS["sector_weight_max"] <= 1.0
