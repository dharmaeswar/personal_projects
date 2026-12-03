"""Tests for the SBL collateral LTV methodology (margin/collateral.py).

Every expected number below is hand-computed from the demo portfolio:
equities $4,000,000 @ 25%, fixed income $3,000,000 @ 10%, structured notes
$1,500,000 @ 35%, funds $2,000,000 @ 20%, commodities $800,000 @ 30%.
Total market value $11,300,000; total lending value $8,835,000.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from margin.collateral import (  # noqa: E402
    CollateralPosition,
    build_collateral_portfolio,
    haircut,
    lending_value,
    margin_call,
    max_loan,
    portfolio_ltv,
    portfolio_totals,
    stress_collateral,
    total_margin_requirement,
)

LOAN = 6_000_000


def test_haircuts_match_documented_methodology():
    assert haircut("Equities") == 0.25
    assert haircut("Fixed Income") == 0.10
    assert haircut("Structured Notes") == 0.35
    assert haircut("Funds") == 0.20
    assert haircut("Commodities") == 0.30


def test_unknown_asset_class_rejected():
    with pytest.raises(ValueError, match="unknown collateral asset class"):
        haircut("Crypto")


def test_lending_value_applies_haircut():
    pos = CollateralPosition("test equities", "Equities", 1_000_000)
    assert lending_value(pos) == 750_000


def test_portfolio_totals():
    totals = portfolio_totals(build_collateral_portfolio())
    assert totals["market_value"] == 11_300_000
    assert totals["lending_value"] == 8_835_000
    # Largest lending value is equities at $3,000,000.
    assert totals["largest_class_share"] == pytest.approx(3_000_000 / 8_835_000)


def test_portfolio_ltv():
    assert portfolio_ltv(build_collateral_portfolio(), LOAN) == pytest.approx(
        6_000_000 / 8_835_000
    )


def test_max_loan_and_headroom():
    positions = build_collateral_portfolio()
    assert max_loan(positions) == pytest.approx(0.70 * 8_835_000)
    assert max_loan(positions) - LOAN == pytest.approx(184_500)


def test_no_margin_call_inside_maintenance():
    # LTV 67.91% is below the 75% maintenance level: no call.
    assert margin_call(build_collateral_portfolio(), LOAN) == 0.0


def test_margin_call_exact_amount_when_breached():
    # A $7,000,000 loan on the same pool: LTV 79.23% > 75% maintenance.
    # Call = 7,000,000 - 0.75 * 8,835,000 = $373,750.
    assert margin_call(build_collateral_portfolio(), 7_000_000) == pytest.approx(373_750)


def test_broad_selloff_triggers_margin_call():
    stressed = stress_collateral(build_collateral_portfolio(), LOAN)
    broad = stressed["Broad sell-off"]
    # Stressed lending value $7,367,250; LTV 81.44%; call $474,562.50.
    assert broad["lending_value"] == pytest.approx(7_367_250)
    assert broad["ltv"] == pytest.approx(6_000_000 / 7_367_250)
    assert broad["margin_call"] == pytest.approx(474_562.50)


def test_single_factor_shocks_smaller_than_broad_selloff():
    stressed = stress_collateral(build_collateral_portfolio(), LOAN)
    broad_call = stressed["Broad sell-off"]["margin_call"]
    for name, row in stressed.items():
        if name != "Broad sell-off":
            assert row["margin_call"] <= broad_call
    # No single-factor shock breaches maintenance on this loan.
    assert stressed["Equities -20%"]["margin_call"] == 0.0
    assert stressed["Commodities -30%"]["margin_call"] == 0.0


def test_total_requirement_adds_derivatives_margin_and_call():
    assert total_margin_requirement(183_876.14, 474_562.50) == pytest.approx(658_438.64)


def test_collateral_runner_produces_report():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "run_collateral.py")],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Portfolio LTV: 67.91%" in proc.stdout
    assert "Margin call: $0.00" in proc.stdout
    report = ROOT / "output" / "collateral_report.json"
    assert report.exists()
    assert "Broad sell-off" in report.read_text()
