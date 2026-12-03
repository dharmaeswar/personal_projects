"""Tests for VaR, stress add-ons and the end-to-end driver run."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from margin.portfolio import (
    build_portfolio,
    historical_var,
    intercommodity_credit,
    stress_losses,
)
from margin.reference import group_margin

ROOT = Path(__file__).resolve().parents[1]


def test_var_ordering_and_sign():
    positions = build_portfolio()
    var99 = historical_var(positions, confidence=0.99)
    var95 = historical_var(positions, confidence=0.95)
    assert var99 > 0
    assert var99 >= var95


def test_stress_losses_nonnegative_and_ranked():
    positions = build_portfolio()
    losses = stress_losses(positions)
    assert len(losses) == 4
    assert all(v >= 0 for v in losses.values())
    # The -30% price shock is the harshest stress on this net-long book.
    assert losses["price -30%, vol unchanged"] == max(losses.values())


def test_intercommodity_credit_bounds():
    positions = build_portfolio()
    groups: dict[str, list] = {}
    for p in positions:
        groups.setdefault(p.group, []).append(p)
    risks = {g: group_margin(ps)["scanning_risk"] for g, ps in groups.items()}
    credit = intercommodity_credit(risks)
    assert credit > 0
    assert credit < sum(risks.values())


def test_driver_run_end_to_end(tmp_path):
    out_dir = tmp_path / "output"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "run_margin.py"), "--output-dir", str(out_dir)],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    report = json.loads((out_dir / "margin_report.json").read_text())
    assert report["initial_margin"] > 0
    assert report["historical_var_99_1d"] > 0
    assert set(report["per_group"]) == {"WTI", "BRENT", "NATGAS"}
    assert report["intercommodity_spread_credit"] > 0
    assert report["total_margin_with_stress_addon"] >= report["initial_margin"]
    for check in report["reference_check"].values():
        assert check["rel_diff"] <= 1e-6
    assert (out_dir / "margin_report.md").exists()
