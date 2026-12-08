#!/usr/bin/env python3
"""Run daily liquidity risk monitoring end to end.

1. Builds the synthetic cleared energy portfolio and its initial margin
   (Python reference implementation of the SPAN-style engine).
2. Fits a GARCH(1,1) model to 1,000 seeded daily returns and forecasts
   next-day volatility.
3. Fits a peaks-over-threshold EVT model to the historical-simulation
   loss series and reports 99% VaR and Expected Shortfall.
4. Runs liquidity stress testing: every stress scenario becomes a
   variation-margin call; coverage is checked against liquid resources.
5. Writes liquidity_report.json/.md (daily monitoring pack).

Usage:
    python run_liquidity.py [--output-dir output] [--liquid-resources 300000]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from liquidity.liquidity import evt_tail, fit_garch, liquidity_stress, seeded_returns
from margin.portfolio import (
    build_portfolio,
    historical_var,
    intercommodity_credit,
    portfolio_value,
    stress_losses,
)
from margin.reference import bs_price, group_margin


def historical_losses(positions, days: int = 1000, seed: int = 7) -> list[float]:
    """Rebuild the historical-simulation daily loss series (seeded)."""
    import random

    rng = random.Random(seed)
    groups = sorted({p.group for p in positions})
    daily_vol = {}
    for g in groups:
        p0 = next(p for p in positions if p.group == g)
        daily_vol[g] = p0.vol / math.sqrt(252)
    base_value = portfolio_value(positions)
    losses = []
    for _ in range(days):
        crude = rng.gauss(0, 1)
        rets = {}
        for g in groups:
            shock = crude if g in ("WTI", "BRENT") else rng.gauss(0, 1)
            idio = rng.gauss(0, 1)
            rets[g] = daily_vol[g] * (0.8 * shock + 0.6 * idio)
        value = 0.0
        for p in positions:
            new_under = p.under * (1 + rets[p.group])
            new_vol = max(p.vol * (1 + 0.1 * rng.gauss(0, 1)), 0.01)
            value += p.qty * p.mult * bs_price(p, new_under, new_vol)
        losses.append(base_value - value)
    return losses


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default="output")
    ap.add_argument("--liquid-resources", type=float, default=300000.0)
    args = ap.parse_args()
    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    positions = build_portfolio()
    groups: dict[str, list] = {}
    for p in positions:
        groups.setdefault(p.group, []).append(p)
    risks = {g: group_margin(ps)["scanning_risk"] for g, ps in groups.items()}
    som = sum(group_margin(ps)["short_option_minimum"] for ps in groups.values())
    initial_margin = sum(risks.values()) - intercommodity_credit(risks) + som

    returns = seeded_returns(days=1000, seed=11)
    garch = fit_garch(returns)

    losses = historical_losses(positions)
    evt = evt_tail(losses, confidence=0.99)
    var99 = historical_var(positions, confidence=0.99)

    stresses = stress_losses(positions)
    liq = liquidity_stress(stresses, initial_margin, args.liquid_resources)

    report = {
        "portfolio": {"positions": len(positions), "groups": sorted(groups)},
        "initial_margin": round(initial_margin, 2),
        "historical_var_99_1d": round(var99, 2),
        "garch": {
            "omega": round(garch["omega"], 8),
            "alpha": garch["alpha"],
            "beta": garch["beta"],
            "log_likelihood": round(garch["log_likelihood"], 2),
            "long_run_daily_vol": round(garch["long_run_daily_vol"], 5),
            "forecast_daily_vol": round(garch["forecast_daily_vol"], 5),
            "forecast_annual_vol": round(garch["forecast_annual_vol"], 4),
        },
        "evt_99": {
            "threshold_95": round(evt["threshold_95"], 2),
            "exceedances": evt["exceedances"],
            "tail_index_xi": round(evt["tail_index_xi"], 4),
            "var_99": round(evt["var"], 2),
            "expected_shortfall_99": round(evt["expected_shortfall"], 2),
        },
        "liquidity_stress": {
            "liquid_resources": liq["liquid_resources"],
            "worst_outflow": round(liq["worst_outflow"], 2),
            "worst_liquidity_coverage_ratio": round(liq["worst_lcr"], 3),
            "worst_funding_gap": round(liq["worst_funding_gap"], 2),
            "any_breach": liq["any_breach"],
            "scenarios": {
                k: {
                    "variation_margin_call": round(v["variation_margin_call"], 2),
                    "liquidity_coverage_ratio": (
                        round(v["liquidity_coverage_ratio"], 3)
                        if math.isfinite(v["liquidity_coverage_ratio"]) else None
                    ),
                    "funding_gap": round(v["funding_gap"], 2),
                    "breach": v["breach"],
                }
                for k, v in liq["scenarios"].items()
            },
        },
    }
    (out_dir / "liquidity_report.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = [
        "# Daily Liquidity Risk Monitoring Report",
        "",
        "Synthetic cleared energy portfolio (WTI / Brent / NatGas futures and options).",
        f"Initial margin: ${initial_margin:,.2f}. Liquid resources: ${args.liquid_resources:,.2f}.",
        "",
        "## Volatility — GARCH(1,1) fit on 1,000 seeded daily returns",
        "",
        f"- alpha {garch['alpha']}, beta {garch['beta']}, omega {garch['omega']:.8f}",
        f"- Long-run daily vol {garch['long_run_daily_vol']:.4%}, forecast next-day vol "
        f"{garch['forecast_daily_vol']:.4%} ({garch['forecast_annual_vol']:.2%} annualised)",
        "",
        "## Tail risk — peaks-over-threshold EVT on the loss series",
        "",
        f"- Threshold (95th pct loss): ${evt['threshold_95']:,.2f} over {evt['exceedances']} exceedances",
        f"- Tail index xi {evt['tail_index_xi']:.4f}; 99% VaR ${evt['var']:,.2f}; "
        f"99% Expected Shortfall ${evt['expected_shortfall']:,.2f}",
        f"- Historical-simulation 99% 1-day VaR ${var99:,.2f} (cross-check)",
        "",
        "## Liquidity stress test — variation-margin calls vs liquid resources",
        "",
    ]
    for name, s in liq["scenarios"].items():
        flag = "BREACH" if s["breach"] else "covered"
        lcr = f"{s['liquidity_coverage_ratio']:.2f}x" if math.isfinite(s["liquidity_coverage_ratio"]) else "n/a (no call)"
        lines.append(
            f"- {name}: VM call ${s['variation_margin_call']:,.2f}, "
            f"LCR {lcr}, "
            f"funding gap ${s['funding_gap']:,.2f} — {flag}"
        )
    lines += [
        "",
        f"Worst outflow ${liq['worst_outflow']:,.2f}; worst LCR {liq['worst_lcr']:.2f}x; "
        f"worst funding gap ${liq['worst_funding_gap']:,.2f}.",
        f"Any breach: {liq['any_breach']}.",
        "",
    ]
    (out_dir / "liquidity_report.md").write_text("\n".join(lines))
    print(f"GARCH forecast annual vol: {garch['forecast_annual_vol']:.2%}")
    print(f"EVT 99% VaR ${evt['var']:,.2f}, ES ${evt['expected_shortfall']:,.2f}")
    print(f"Worst liquidity outflow ${liq['worst_outflow']:,.2f}, worst LCR {liq['worst_lcr']:.2f}x, "
          f"breach: {liq['any_breach']}")
    print(f"Report written to {out_dir / 'liquidity_report.json'}")


if __name__ == "__main__":
    main()
