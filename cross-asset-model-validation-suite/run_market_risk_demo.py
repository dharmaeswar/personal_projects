"""Seeded demo: daily market-risk review of a cross-asset book.

Builds a five-asset-class portfolio (rates, equities, FX, securitized,
crypto), prints exposures, sensitivities, 95%/99% VaR, expected
shortfall and the stress-test table, and writes
``reports/daily_exposure.json`` and ``reports/daily_exposure.csv``.

All data is synthetic and seeded (seed 42). Nothing here describes a
real portfolio, position, or production number.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from model_validation_suite.market_risk import (  # noqa: E402
    Portfolio,
    Position,
    daily_exposure_report,
    write_report_json,
    write_scenario_csv,
)


def demo_portfolio():
    rng = random.Random(42)
    returns = [rng.gauss(0.0, 0.008) for _ in range(250)]
    positions = [
        Position("UST 10Y rates book", "rates", 42_000_000, dv01=38_000),
        Position("IG corporate rates book", "rates", 18_000_000, dv01=12_000),
        Position("US large-cap equities", "equities", 25_000_000, delta=250_000, vega=9_000),
        Position("EUR/USD FX book", "fx", 12_000_000, delta=120_000),
        Position("Agency MBS securitized", "securitized", 15_000_000, dv01=9_000, vega=2_000),
        Position("BTC/USD crypto", "crypto", 3_000_000, delta=30_000),
    ]
    return Portfolio(positions, daily_returns=returns)


def main():
    portfolio = demo_portfolio()
    report = daily_exposure_report(portfolio, confidence=0.95)
    var99 = portfolio.historical_var(0.99)
    es99 = portfolio.expected_shortfall(0.99)
    print(f"Market value:          ${report['market_value']:,.0f}")
    print(f"95% VaR:               ${report['var']:,.0f} "
          f"({report['var_as_pct_of_market_value']:.2%} of market value)")
    print(f"95% expected shortfall: ${report['expected_shortfall']:,.0f}")
    print(f"99% VaR:               ${var99:,.0f}")
    print(f"99% expected shortfall: ${es99:,.0f}")
    print(f"Sensitivities: DV01 ${report['sensitivities']['dv01']:,.0f}, "
          f"delta ${report['sensitivities']['delta']:,.0f}, "
          f"vega ${report['sensitivities']['vega']:,.0f}")
    print(f"Worst scenario: {report['worst_scenario']} "
          f"(${report['worst_scenario_pnl']:,.0f})")
    print("Stress table:")
    for row in report["scenarios"]:
        print(f"  {row['scenario']:<24} ${row['total_pnl']:>14,.0f}")
    out_dir = Path(__file__).resolve().parent / "reports"
    out_dir.mkdir(exist_ok=True)
    write_report_json(report, out_dir / "daily_exposure.json")
    write_scenario_csv(report, out_dir / "daily_exposure.csv")
    print(f"Wrote {out_dir / 'daily_exposure.json'}")
    print(f"Wrote {out_dir / 'daily_exposure.csv'}")


if __name__ == "__main__":
    main()
