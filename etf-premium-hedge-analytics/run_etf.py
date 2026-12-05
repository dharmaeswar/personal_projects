"""Demo: synthetic fixed-income ETF — iNAV, premium, arbitrage signal,
hedge ratios and execution costs.  All data is synthetic and seeded."""

import random

from etf_analytics.arbitrage import CreationCosts, arbitrage_signal
from etf_analytics.execution import (
    effective_spread_bps,
    market_impact_bps,
    venue_comparison,
    vwap_slippage_bps,
)
from etf_analytics.hedge import fit_hedge_ratios, residual_risk_pct
from etf_analytics.nav import BasketBond, premium_summary
from etf_analytics.report import json_report, text_report

# Synthetic 8-bond creation-unit basket (par, clean price per 100).
BASKET = [
    BasketBond("UST 4.25% 2030", 12_000_000, 99.50),
    BasketBond("UST 3.75% 2033", 10_000_000, 96.25),
    BasketBond("IG Corp 5.10% 2029", 8_000_000, 101.75),
    BasketBond("IG Corp 4.60% 2032", 8_000_000, 98.40),
    BasketBond("HY Corp 6.80% 2028", 5_000_000, 97.10, stale=True),
    BasketBond("MBS 5.50% 2054", 9_000_000, 99.80),
    BasketBond("MBS 6.00% 2053", 7_000_000, 101.20, stale=True),
    BasketBond("Agency 4.90% 2027", 6_000_000, 100.10),
]
SHARES_OUTSTANDING = 2_500_000
MARKET_PRICE = 26.42


def demo_returns(days=60, seed=7):
    """Seeded daily returns: ETF = 0.6*rates + 0.35*credit + 0.2*sec + noise."""
    rng = random.Random(seed)
    rates, credit, sec, etf = [], [], [], []
    for _ in range(days):
        r = rng.gauss(0, 0.004)
        c = rng.gauss(0, 0.006)
        s = rng.gauss(0, 0.005)
        e = 0.60 * r + 0.35 * c + 0.20 * s + rng.gauss(0, 0.0015)
        rates.append(r)
        credit.append(c)
        sec.append(s)
        etf.append(e)
    return etf, {"rates": rates, "credit": credit, "securitized": sec}


def main():
    premium = premium_summary(BASKET, SHARES_OUTSTANDING, MARKET_PRICE)
    signal, edge = arbitrage_signal(premium["premium_bps"], CreationCosts())
    etf_returns, factors = demo_returns()
    hedge = fit_hedge_ratios(etf_returns, factors)
    execution = {
        "effective_spread_bps": round(
            effective_spread_bps(26.43, 26.415, "buy"), 2),
        "vwap_slippage_bps": vwap_slippage_bps(
            [(26.41, 40_000), (26.43, 35_000), (26.44, 25_000)], 26.42),
        "impact_bps": market_impact_bps(100_000, 1_200_000, 55.0),
    }
    venues = venue_comparison([
        {"name": "Exchange", "spread_bps": 3.8, "impact_bps": 6.2},
        {"name": "RFQ dealer", "spread_bps": 5.5, "impact_bps": 2.1},
        {"name": "Dark ATS", "spread_bps": 2.9, "impact_bps": 8.4},
    ])
    execution["cheapest_venue"] = venues[0]["name"]
    execution["cheapest_total_bps"] = venues[0]["total_bps"]
    print(text_report(premium, signal, edge, hedge, execution))
    print()
    print(f"Residual (unhedged) variance share: "
          f"{residual_risk_pct(hedge['r_squared']):.2f}%")
    print()
    print(json_report(premium, signal, edge, hedge, execution))


if __name__ == "__main__":
    main()
