"""Tests for the C++17 margin engine: hand-computed cases."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from margin.reference import Position, bs_price, group_margin

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "margin_engine.cpp"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    build = tmp_path_factory.mktemp("build")
    binary = build / "margin_engine"
    proc = subprocess.run(
        ["g++", "-std=c++17", "-O2", "-o", str(binary), str(SRC)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    return binary


def run_engine(engine, positions, tmp_path):
    pos_file = tmp_path / "positions.tsv"
    pos_file.write_text("\n".join(p.to_tsv() for p in positions) + "\n")
    margins = tmp_path / "margins.tsv"
    scenarios = tmp_path / "scenarios.tsv"
    proc = subprocess.run(
        [str(engine), str(pos_file), str(margins), str(scenarios)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    out = {}
    for line in margins.read_text().splitlines():
        g, risk, worst, som = line.split("\t")
        out[g] = {
            "scanning_risk": float(risk),
            "worst_scenario": int(worst),
            "short_option_minimum": float(som),
        }
    return out


def fut(group="WTI", qty=10, under=75.0, scan=5.0, mult=1000.0):
    return Position(group, "CLF7", "FUT", qty, under, 0, 0, 0.30, 0.04, mult, scan, 0.10)


def test_single_long_future_scanning_risk(engine, tmp_path):
    """10 long futures, scan range 5, mult 1000: worst loss is 10*1000*5."""
    out = run_engine(engine, [fut()], tmp_path)
    assert out["WTI"]["scanning_risk"] == pytest.approx(50000.0)
    assert out["WTI"]["worst_scenario"] in (14, 15)  # full-range down move
    assert out["WTI"]["short_option_minimum"] == pytest.approx(0.0)


def test_short_future_scanning_risk(engine, tmp_path):
    """8 short futures: worst loss is the full-range up move, scenario 12/13/16."""
    out = run_engine(engine, [fut(qty=-8)], tmp_path)
    assert out["WTI"]["scanning_risk"] == pytest.approx(40000.0)
    assert out["WTI"]["worst_scenario"] in (12, 13, 16)


def test_hedged_futures_net_to_zero(engine, tmp_path):
    """Equal long/short futures in one group: no scanning risk."""
    out = run_engine(engine, [fut(qty=10), fut(qty=-10)], tmp_path)
    assert out["WTI"]["scanning_risk"] == pytest.approx(0.0)


def test_short_option_minimum(engine, tmp_path):
    """5 short calls: SOM = 5 * 1000 * 0.25 * 5 = 6250."""
    call = Position("WTI", "CL 80C", "CALL", -5, 75.0, 80.0, 0.25, 0.30, 0.04, 1000, 5.0, 0.10)
    out = run_engine(engine, [call], tmp_path)
    assert out["WTI"]["short_option_minimum"] == pytest.approx(6250.0)


def test_put_call_parity_python_reference():
    """Black-Scholes must satisfy put-call parity exactly."""
    call = Position("WTI", "C", "CALL", 1, 75.0, 80.0, 0.25, 0.30, 0.04, 1, 5.0, 0.10)
    put = Position("WTI", "P", "PUT", 1, 75.0, 80.0, 0.25, 0.30, 0.04, 1, 5.0, 0.10)
    import math

    lhs = bs_price(call, 75.0, 0.30) - bs_price(put, 75.0, 0.30)
    rhs = 75.0 - 80.0 * math.exp(-0.04 * 0.25)
    assert lhs == pytest.approx(rhs, rel=1e-12)


def test_cpp_matches_python_reference(engine, tmp_path):
    """C++ and Python reference agree on a mixed futures+options group."""
    positions = [
        fut(qty=10),
        Position("WTI", "CL 80C", "CALL", 5, 75.0, 80.0, 0.25, 0.30, 0.04, 1000, 5.0, 0.10),
        Position("WTI", "CL 70P", "PUT", -5, 75.0, 70.0, 0.25, 0.30, 0.04, 1000, 5.0, 0.10),
    ]
    out = run_engine(engine, positions, tmp_path)
    ref = group_margin(positions)
    assert out["WTI"]["scanning_risk"] == pytest.approx(ref["scanning_risk"], rel=1e-6)
    assert out["WTI"]["worst_scenario"] == ref["worst_scenario"]
    assert out["WTI"]["short_option_minimum"] == pytest.approx(
        ref["short_option_minimum"], rel=1e-9
    )


def test_engine_rejects_bad_kind(engine, tmp_path):
    pos_file = tmp_path / "bad.tsv"
    pos_file.write_text("WTI\tX\tSWAP\t1\t75\t0\t0\t0.30\t0.04\t1000\t5\t0.10\n")
    proc = subprocess.run(
        [str(engine), str(pos_file), str(tmp_path / "m.tsv"), str(tmp_path / "s.tsv")],
        capture_output=True, text=True,
    )
    assert proc.returncode != 0
