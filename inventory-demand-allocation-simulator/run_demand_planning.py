#!/usr/bin/env python3
"""Run the demand-planning layer: cohort conversion, conversion model,
price elasticity and expected orders from open reservations.

Usage: python run_demand_planning.py [--open-weeks N]

`--open-weeks` treats the last N reservation cohorts as still open and
reports the expected orders they will produce.
"""

from __future__ import annotations

import argparse

from inventory_ds import data_gen, demand_planning


def main() -> None:
    parser = argparse.ArgumentParser(description="Demand-planning analysis")
    parser.add_argument("--open-weeks", type=int, default=4,
                        help="Latest cohorts treated as still-open reservations")
    args = parser.parse_args()

    reservations = data_gen.generate_reservations()
    max_week = int(reservations["cohort_week"].max())
    resolved = reservations[reservations["cohort_week"] < max_week - args.open_weeks + 1]
    open_res = reservations[reservations["cohort_week"] >= max_week - args.open_weeks + 1]

    cohorts = demand_planning.cohort_conversion(resolved)
    by_variant = demand_planning.conversion_by_variant(resolved)
    model = demand_planning.fit_conversion_model(resolved)
    elasticity = demand_planning.price_elasticity(resolved)
    backtest = demand_planning.backtest_conversion(resolved)
    expected = demand_planning.expected_orders(
        open_res, by_variant.groupby("variant").agg(
            conversion_rate=("conversion_rate", "mean"),
            ci_low=("ci_low", "mean"),
            ci_high=("ci_high", "mean")).reset_index())

    print(f"Reservations: {len(reservations):,} over {max_week + 1} cohorts; "
          f"overall conversion {resolved['converted'].mean():.1%}")
    print(f"Conversion model holdout: accuracy {model['holdout_accuracy']:.3f}, "
          f"AUC {model['holdout_auc']:.3f}, log-price coef "
          f"{model['log_price_coefficient']:.2f}")
    print("Elasticity (log-log, per variant):")
    for _, row in elasticity.iterrows():
        print(f"  {row['variant']}: {row['elasticity']:.2f} "
              f"(p={row['elasticity_p_value']:.2g}, R2={row['r_squared']:.2f})")
    print(f"Conversion backtest mean abs error: {backtest['abs_error'].mean():.3f}")
    print(f"Expected orders from {len(open_res):,} open reservations: "
          f"{expected['expected_orders'].sum():.0f} "
          f"({expected['expected_orders_low'].sum():.0f}-"
          f"{expected['expected_orders_high'].sum():.0f})")


if __name__ == "__main__":
    main()
