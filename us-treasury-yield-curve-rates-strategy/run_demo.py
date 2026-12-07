"""Demo: fit the seeded Treasury curve, print the strategy note, then
price the cash-futures basis on a seeded deliverable basket."""

from rates.basis import (
    DeliverableBond,
    basis_signal,
    basis_table,
    cheapest_to_deliver,
    ctd_switch_analysis,
    hedge_ratio_dv01,
    repo_specialness_bps,
)
from rates.report import analyse, strategy_note

# Seeded deliverable basket for the March futures contract (all data
# synthetic): the 5.00% 2028 trades special in repo at 2% vs 4.5% GC.
BASKET = [
    DeliverableBond("UST 4.25% 2030", 0.0425, 7.0, 99.50, 0.92, 0.045),
    DeliverableBond("UST 3.75% 2033", 0.0375, 10.0, 96.25, 0.88, 0.045),
    DeliverableBond("UST 5.00% 2028", 0.05, 5.0, 101.75, 0.95, 0.02),
]
FUTURES_PRICE = 108.00
DAYS_TO_DELIVERY = 60


def main():
    result = analyse()
    print(strategy_note(result))
    print()
    print("Cash-futures basis (60 days to delivery, futures 108.00):")
    for row in basis_table(BASKET, FUTURES_PRICE, DAYS_TO_DELIVERY):
        print(f"  {row['name']}: CF {row['conversion_factor']}, gross "
              f"{row['gross_basis_bps']} bps, carry "
              f"{row['carry_points']} pts, net {row['net_basis_bps']} bps, "
              f"implied repo {row['implied_repo_pct']}% "
              f"-> {basis_signal(row['net_basis_bps'])}")
    ctd = cheapest_to_deliver(BASKET, FUTURES_PRICE, DAYS_TO_DELIVERY)
    switch = ctd_switch_analysis(
        BASKET, FUTURES_PRICE, DAYS_TO_DELIVERY, 0.09)
    print(f"Cheapest to deliver: {ctd}; if its repo specialness is lost "
          f"(+9pp), CTD becomes {switch['ctd_after']} "
          f"(switched: {switch['switched']})")
    print(f"Repo specialness on the CTD: "
          f"{repo_specialness_bps(0.045, 0.02)} bps; DV01 hedge ratio "
          f"(bond 0.0008 vs futures 0.0006): "
          f"{hedge_ratio_dv01(0.0008, 0.0006)}")


if __name__ == "__main__":
    main()
