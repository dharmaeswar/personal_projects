"""Seeded yield-management demo: 3 nameplates, base vs optimized pricing."""
from shopper_pricing.yield_mgmt import demo


def main():
    out = demo()
    print("BASE CASE (base price, no incentive)")
    for p in out["base"]:
        print(f"  {p.nameplate}: {p.units_sold} units, "
              f"contribution ${p.contribution:,.2f}")
    print(f"  TOTAL contribution: ${out['base_total']:,.2f}")
    print()
    print("OPTIMIZED (grid search over price moves x incentive tactics)")
    for p in out["optimized"]:
        print(f"  {p.nameplate}: price ${p.price:,.2f} + {p.tactic}, "
              f"demand {p.demand}, units {p.units_sold}, "
              f"contribution ${p.contribution:,.2f}")
    print(f"  TOTAL contribution: ${out['optimized_total']:,.2f}")
    print(f"  UPLIFT vs base: "
          f"${out['optimized_total'] - out['base_total']:,.2f}")


if __name__ == "__main__":
    main()
