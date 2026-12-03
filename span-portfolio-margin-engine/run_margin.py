#!/usr/bin/env python3
"""Run the SPAN-style portfolio margin engine end to end.

1. Builds the synthetic energy portfolio.
2. Compiles the C++17 engine (g++ -std=c++17 -O2) and runs it.
3. Cross-checks every C++ group result against the independent Python
   reference implementation (tolerance 1e-6 relative).
4. Applies intercommodity spread credits, computes 99% historical-sim
   VaR and stress-scenario losses, and writes margin_report.json/.md.

Usage:
    python run_margin.py [--output-dir output]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from margin.portfolio import (
    build_portfolio,
    historical_var,
    intercommodity_credit,
    stress_losses,
)
from margin.reference import group_margin

TOL = 1e-6


def compile_engine(build_dir: Path) -> Path:
    build_dir.mkdir(parents=True, exist_ok=True)
    binary = build_dir / "margin_engine"
    src = ROOT / "src" / "margin_engine.cpp"
    cmd = ["g++", "-std=c++17", "-O2", "-o", str(binary), str(src)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        raise SystemExit("C++ compile failed")
    return binary


def parse_margins(path: Path) -> dict[str, dict]:
    out = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        group, risk, worst, som = line.split("\t")
        out[group] = {
            "scanning_risk": float(risk),
            "worst_scenario": int(worst),
            "short_option_minimum": float(som),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default="output")
    args = ap.parse_args()
    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    positions = build_portfolio()
    pos_file = out_dir / "positions.tsv"
    pos_file.write_text("\n".join(p.to_tsv() for p in positions) + "\n")

    binary = compile_engine(ROOT / "build")
    margins_file = out_dir / "margins.tsv"
    scenarios_file = out_dir / "scenarios.tsv"
    proc = subprocess.run(
        [str(binary), str(pos_file), str(margins_file), str(scenarios_file)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        raise SystemExit("margin engine failed")
    cpp = parse_margins(margins_file)

    # Cross-check against the independent Python reference.
    groups: dict[str, list] = {}
    for p in positions:
        groups.setdefault(p.group, []).append(p)
    check = {}
    for g, ps in groups.items():
        ref = group_margin(ps)
        c = cpp[g]
        for key in ("scanning_risk", "short_option_minimum"):
            denom = max(abs(ref[key]), 1.0)
            rel = abs(ref[key] - c[key]) / denom
            check[f"{g}.{key}"] = {"cpp": c[key], "python": ref[key], "rel_diff": rel}
            assert rel <= TOL, f"C++/Python mismatch on {g}.{key}: {c[key]} vs {ref[key]}"
        assert ref["worst_scenario"] == c["worst_scenario"], f"worst scenario mismatch on {g}"
    print("C++ vs Python reference: all groups agree within 1e-6 relative.")

    group_risks = {g: cpp[g]["scanning_risk"] for g in cpp}
    credit = intercommodity_credit(group_risks)
    som_total = sum(cpp[g]["short_option_minimum"] for g in cpp)
    initial_margin = sum(group_risks.values()) - credit + som_total
    var99 = historical_var(positions)
    var95 = historical_var(positions, confidence=0.95)
    stresses = stress_losses(positions)
    worst_stress = max(stresses.values())
    stress_addon = max(worst_stress - initial_margin, 0.0)

    report = {
        "portfolio": {"positions": len(positions), "groups": sorted(groups)},
        "per_group": {
            g: {
                "scanning_risk": round(cpp[g]["scanning_risk"], 2),
                "worst_scenario": cpp[g]["worst_scenario"],
                "short_option_minimum": round(cpp[g]["short_option_minimum"], 2),
            }
            for g in sorted(cpp)
        },
        "intercommodity_spread_credit": round(credit, 2),
        "initial_margin": round(initial_margin, 2),
        "historical_var_99_1d": round(var99, 2),
        "historical_var_95_1d": round(var95, 2),
        "margin_covers_var99": initial_margin >= var99,
        "stress_losses": {k: round(v, 2) for k, v in stresses.items()},
        "stress_addon": round(stress_addon, 2),
        "total_margin_with_stress_addon": round(initial_margin + stress_addon, 2),
        "reference_check": check,
    }
    (out_dir / "margin_report.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = [
        "# SPAN-Style Portfolio Margin Report",
        "",
        "Synthetic cleared energy portfolio (WTI / Brent / NatGas futures and options).",
        "",
        "## Initial margin",
        "",
        "| Group | Scanning risk | Worst scenario | Short option minimum |",
        "|---|---:|---:|---:|",
    ]
    for g in sorted(cpp):
        lines.append(
            f"| {g} | ${cpp[g]['scanning_risk']:,.2f} | {cpp[g]['worst_scenario']} | "
            f"${cpp[g]['short_option_minimum']:,.2f} |"
        )
    lines += [
        "",
        f"- Intercommodity spread credit: ${credit:,.2f}",
        f"- **Initial margin: ${initial_margin:,.2f}**",
        "",
        "## VaR and stress",
        "",
        f"- 1-day historical-simulation VaR (99%): ${var99:,.2f}",
        f"- 1-day historical-simulation VaR (95%): ${var95:,.2f}",
        f"- Margin covers 99% VaR: {'yes' if initial_margin >= var99 else 'NO'}",
        "",
        "| Stress scenario | Loss |",
        "|---|---:|",
    ]
    for name, loss in stresses.items():
        lines.append(f"| {name} | ${loss:,.2f} |")
    lines += [
        "",
        f"- Stress add-on (worst stress loss above margin): ${stress_addon:,.2f}",
        f"- **Total margin with stress add-on: ${initial_margin + stress_addon:,.2f}**",
        "",
        "C++ engine and independent Python reference agree within 1e-6 relative on every group.",
        "",
    ]
    (out_dir / "margin_report.md").write_text("\n".join(lines))
    print(f"Initial margin: ${initial_margin:,.2f}")
    print(f"99% 1-day VaR:   ${var99:,.2f}  (margin covers VaR: {initial_margin >= var99})")
    print(f"Stress add-on:   ${stress_addon:,.2f}")
    print(f"Report written to {out_dir / 'margin_report.json'}")


if __name__ == "__main__":
    main()
