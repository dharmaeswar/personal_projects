"""Demo: synthetic fixed-income ETF — iNAV, premium, arbitrage signal,
hedge ratios and execution costs.  All data is synthetic and seeded."""

import random

from etf_analytics.arbitrage import CreationCosts, arbitrage_signal
from etf_analytics.backtest import (
    BacktestCosts,
    position_cap,
    run_backtest,
    stress_costs,
)
from etf_analytics.credit_basis import (
    IndexConstituent,
    basis_signal,
    basis_table,
    etf_vs_index_basis_bps,
    index_basis_bps,
    index_spread_bps,
    roll_cost_bps,
)
from etf_analytics.execution import (
    effective_spread_bps,
    market_impact_bps,
    venue_comparison,
    vwap_slippage_bps,
)
from etf_analytics.hedge import fit_hedge_ratios, residual_risk_pct
from etf_analytics.in_kind import (
    InKindLine,
    MonitoredOrder,
    OrderMonitor,
    capture_order,
    rebalance_trades,
    rebalance_turnover,
)
from etf_analytics.inventory import (
    InventoryPosition,
    concentration,
    inventory_value,
    max_additional_par,
    pnl_attribution,
    sector_exposure,
    size_check,
)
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
    print()
    # In-kind order: negotiate the creation-unit basket with brokers,
    # then rebalance the book toward the target weights and monitor fills.
    order = capture_order([
        InKindLine("UST 4.25% 2030", 12_000_000, 12_000_000, 99.50, 99.50),
        InKindLine("IG Corp 5.10% 2029", 8_000_000, 8_000_000, 101.90, 101.75),
        InKindLine("HY Corp 6.80% 2028", 5_000_000, 2_000_000, 97.10, 97.10),
    ])
    print(f"In-kind capture: {order['captured']} captured, "
          f"{order['renegotiate']} to renegotiate, {order['rejected']} rejected, "
          f"fill rate {order['fill_rate']:.0%}")
    current = {"UST 4.25% 2030": 12_000_000, "IG Corp 5.10% 2029": 8_000_000}
    prices = {"UST 4.25% 2030": 99.50, "IG Corp 5.10% 2029": 101.75}
    trades = rebalance_trades(current, {"UST 4.25% 2030": 0.7,
                                        "IG Corp 5.10% 2029": 0.3}, prices)
    total_par = sum(current.values())
    print(f"Rebalance: {len(trades)} trades, turnover "
          f"{rebalance_turnover(trades, total_par):.1%}")
    for trade in trades:
        print(f"  {trade.action} {trade.par:,.0f} par of {trade.name}")
    monitor = OrderMonitor()
    monitor.add(MonitoredOrder("ORD-1", "UST 4.25% 2030", placed_min=0.0,
                               target_par=12_000_000, filled_par=12_000_000,
                               last_price=99.50, reference_price=99.50))
    monitor.add(MonitoredOrder("ORD-2", "IG Corp 5.10% 2029", placed_min=0.0,
                               target_par=8_000_000, filled_par=4_000_000,
                               last_price=101.75, reference_price=101.75))
    monitor.update("ORD-1", state="FILLED")
    print(f"Order monitor: {len(monitor.stale_orders(now_min=45.0))} stale, "
          f"{len(monitor.price_breaches())} price breaches; "
          f"ORD-2 fill rate {monitor.fill_rate('ORD-2'):.0%}")
    print()
    # Inventory: the residual desk book left over from voice trades —
    # exposure by sector, concentration, one-day P&L split into carry
    # and mark moves, and headroom inside the desk's DV01 limit.
    book = [
        InventoryPosition("UST 4.25% 2030", "rates", 12_000_000, 99.40, 99.50, 4.25, 9_600.0),
        InventoryPosition("UST 3.75% 2033", "rates", 10_000_000, 96.10, 96.25, 3.75, 8_800.0),
        InventoryPosition("IG Corp 5.10% 2029", "credit", 8_000_000, 101.60, 101.75, 5.10, 6_400.0),
        InventoryPosition("HY Corp 6.80% 2028", "credit", 5_000_000, 97.00, 97.10, 6.80, 2_500.0),
        InventoryPosition("MBS 5.50% 2054", "securitized", 9_000_000, 99.70, 99.80, 5.50, 7_200.0),
    ]
    exposures = sector_exposure(book)
    conc = concentration(book)
    pnl = pnl_attribution(book, days=1)
    sizing = size_check(book, 50_000.0)
    print(f"Inventory: ${inventory_value(book):,.0f} across "
          f"{len(book)} positions; largest {conc['largest_name']} "
          f"({conc['largest_share_pct']}% of book, HHI {conc['hhi']})")
    print("Sector exposure: " + "; ".join(
        f"{sector} {slot['share_pct']}% (${slot['value']:,.0f}, "
        f"DV01 ${slot['dv01']:,.0f})" for sector, slot in exposures.items()))
    print(f"One-day P&L: ${pnl['total']:,.2f} "
          f"(carry ${pnl['carry']:,.2f}, mark ${pnl['mark']:,.2f})")
    print(f"DV01 ${sizing['total_dv01']:,.0f} of ${sizing['limit']:,.0f} limit "
          f"({sizing['utilization_pct']}% used); headroom fits "
          f"${max_additional_par(sizing['headroom'], 0.0008):,.0f} more par "
          f"at $0.0008 DV01 per $1 par")
    print()
    # Credit basis & backtest: a seeded 3-name CDX-style index versus its
    # constituents, the ETF premium net of the index basis, and a 60-day
    # backtest of the basis signal with execution costs and stress cases.
    constituents = [
        IndexConstituent("IG Corp A", 0.40, 80.0, 85.0, 0.0008),
        IndexConstituent("IG Corp B", 0.35, 120.0, 110.0, 0.0006),
        IndexConstituent("IG Corp C", 0.25, 200.0, 215.0, 0.0005),
    ]
    idx_spread = index_spread_bps(constituents)
    idx_basis = index_basis_bps(constituents, 130.0)
    rows = basis_table(constituents)
    print(f"Credit index: spread {idx_spread} bps vs index {130.0} bps, "
          f"index basis {idx_basis} bps; ETF premium net of basis "
          f"{etf_vs_index_basis_bps(premium['premium_bps'], idx_basis)} bps")
    for row in rows:
        print(f"  {row['name']}: CDS {row['cds_spread_bps']} bps, cash "
              f"{row['bond_spread_bps']} bps, basis {row['basis_bps']} bps "
              f"-> {basis_signal(row['basis_bps'])}")
    print(f"  Index roll cost: {roll_cost_bps(120.0, 126.0, 3)} bps/month; "
          f"liquidity cap on $1m vs $5m ADV: "
          f"${position_cap(1_000_000.0, 5_000_000.0):,.0f}")
    rng = random.Random(11)
    basis_series, returns = [], []
    for _ in range(60):
        b = rng.gauss(2.0, 8.0)
        basis_series.append(b)
        returns.append(0.0001 * b + rng.gauss(0, 0.006))
    signals = [1 if b > 5.0 else (-1 if b < -5.0 else 0) for b in basis_series]
    bt = run_backtest(signals, returns, BacktestCosts())
    stressed = stress_costs(signals, returns, {"1x": 1.0, "2x": 2.0, "4x": 4.0})
    print(f"Backtest (60 days, basis signal): {bt['trades']} trades, "
          f"total {bt['total_return_pct']}%, annualised "
          f"{bt['annualised_return_pct']}%, Sharpe {bt['sharpe_ratio']}, "
          f"max drawdown {bt['max_drawdown_pct']}%, hit rate "
          f"{bt['hit_rate_pct']}%, final equity ${bt['final_equity']:,.2f}")
    print("  Stressed execution costs (total return %): " + "; ".join(
        f"{k} {v}%" for k, v in stressed.items()))


if __name__ == "__main__":
    main()
