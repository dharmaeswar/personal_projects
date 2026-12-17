"""Prime client risk report driver: exposures, concentration, leverage,
margin call and P&L attribution for the synthetic demo portfolio.

Writes output/prime_report.json and prints a short summary.
"""

from __future__ import annotations

import json
from pathlib import Path

from margin.portfolio import build_portfolio
from margin.prime import client_risk_report

ROOT = Path(__file__).resolve().parent
# Demo client equity and the initial margin from run_margin.py's report.
EQUITY = 250_000.0
REQUIRED_MARGIN = 183_876.14


def main() -> None:
    report = client_risk_report(build_portfolio(), EQUITY, REQUIRED_MARGIN)
    out = ROOT / "output" / "prime_report.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    conc, lev, attr = (report["concentration"], report["leverage"],
                       report["pnl_attribution"])
    print(f"Gross exposure ${conc['total_gross']:,.2f} | top group "
          f"{conc['top_group']} {conc['top_share']:.1%} | HHI "
          f"{conc['hhi']:.3f} | breach {conc['breach']}")
    print(f"Leverage {lev['leverage']:.2f}x | margin call "
          f"${lev['margin_call']:,.2f} | excess equity "
          f"${lev['excess_equity']:,.2f}")
    print(f"P&L attribution (price -5%, vol +25%): price "
          f"${attr['price_effect']:,.2f}, vol ${attr['vol_effect']:,.2f}, "
          f"residual ${attr['residual']:,.2f}, total "
          f"${attr['total_pnl']:,.2f}")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
