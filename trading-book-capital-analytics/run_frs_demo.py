"""Demo runner: FRS resource analytics over the synthetic book.

Funding cost of the book's trades, collateral allocation in base and
stressed conditions, cross-CCP margin benefit, exposures against
limits, and RWA / capital attributed by desk.
"""

from capital.capital import capital, rwa
from capital.frs_resources import (
    FundingTrade,
    NettingSet,
    allocate_collateral,
    cross_ccp_margin,
    cross_margin_benefit,
    embedded_option_value,
    expected_funded_life,
    exposure_vs_limits,
    liquidity_valuation_adjustment,
    rwa_attribution,
    separate_ccp_margin,
)
from capital.trades import build_book

SCENARIO_RATES = [0.02, 0.025, 0.03, 0.035, 0.04, 0.045, 0.05]


def main():
    book = build_book()
    print(f"book: {len(book)} synthetic trades, RWA ${rwa(book) / 1e6:,.2f}m, "
          f"capital (8%) ${capital(book) / 1e6:,.2f}m")

    # Funding: a 5y callable term funding trade, 50bps spread, callable
    # after 1y if the funding rate falls below 3.5%.
    trade = FundingTrade("FUND-1", 100_000_000.0, 5.0, 50.0,
                         callable=True, call_date_years=1.0, call_rate=0.035)
    exposure = 80_000_000.0
    lva = liquidity_valuation_adjustment(trade, exposure, SCENARIO_RATES)
    opt = embedded_option_value(trade, exposure, SCENARIO_RATES)
    print(f"\nfunding trade {trade.trade_id}: expected funded life "
          f"{expected_funded_life(trade, SCENARIO_RATES):.2f}y of {trade.maturity_years:.0f}y, "
          f"LVA ${lva:,.0f}, embedded call option worth ${opt:,.0f}")

    # Collateral: one netting set per desk, pool of $100m.
    sets = [
        NettingSet("Rates", 50_000_000.0, 0.02, 0.05, 120.0),
        NettingSet("Credit", 40_000_000.0, 0.05, 0.10, 200.0),
        NettingSet("Equities", 30_000_000.0, 0.10, 0.20, 80.0),
    ]
    for stress in (False, True):
        result = allocate_collateral(sets, 100_000_000.0, stress=stress)
        print(f"\ncollateral ${100_000_000:,.0f} ({'stressed' if stress else 'base'} haircuts): "
              f"unmet ${result['unmet_exposure']:,.0f}, funding cost saved "
              f"${result['funding_cost_saved']:,.0f}")
        for set_id, posted in result["allocation"].items():
            print(f"  {set_id:10s} posted ${posted:>14,.0f}")

    # Cross-CCP margin: offsetting cleared exposures.
    exposures = {"CCP-A": 100_000_000.0, "CCP-B": -80_000_000.0}
    rates = {"CCP-A": 0.05, "CCP-B": 0.05}
    print(f"\nCCP margin: separate ${separate_ccp_margin(exposures, rates):,.0f}, "
          f"cross-margined ${cross_ccp_margin(exposures, rates):,.0f}, "
          f"benefit {cross_margin_benefit(exposures, rates):.1%}")

    # Exposures vs limits, and RWA by desk.
    print("\nexposure vs limits:")
    limits = {"Rates": 60_000_000.0, "FX": 40_000_000.0, "Equities": 25_000_000.0,
              "Credit": 45_000_000.0, "Commodities": 20_000_000.0}
    desk_exposure = {d: sum(t.notional for t in book if t.desk == d) for d in limits}
    for row in exposure_vs_limits({k: abs(v) for k, v in desk_exposure.items()}, limits):
        flag = "BREACH" if row["breach"] else "ok"
        print(f"  {row['business']:12s} ${row['exposure'] / 1e6:6,.1f}m / "
              f"${row['limit'] / 1e6:,.0f}m ({row['utilisation']:.0%} used) {flag}")
    print("\nRWA / capital by desk:")
    for desk, values in rwa_attribution(book).items():
        print(f"  {desk:12s} RWA ${values['rwa'] / 1e6:7,.2f}m   capital ${values['capital'] / 1e6:6,.2f}m")


if __name__ == "__main__":
    main()
