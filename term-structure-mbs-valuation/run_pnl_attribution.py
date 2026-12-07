"""Demo PnL attribution run: one quarter on the sample agency pool.

Rates rise 25bp, OAS widens 20bp, and realised prepayments run at 150 PSA
against a 100 PSA model assumption.  Prints the attribution table.

Run:  python run_pnl_attribution.py
"""

from __future__ import annotations

import numpy as np

from term_structure_mbs import (
    Pool,
    attribute_pnl,
    attribution_table,
    fit_nelson_siegel,
    solve_oas,
    static_price,
)
from term_structure_mbs.prepay_tuning import fit_psa

MATURITIES = np.array([0.25, 0.5, 1, 2, 3, 5, 7, 10, 20, 30], dtype=float)
YIELDS = np.array([0.052, 0.051, 0.049, 0.046, 0.044, 0.0425, 0.0425, 0.0435, 0.046, 0.0455])


def main() -> None:
    curve_t0, _ = fit_nelson_siegel(MATURITIES, YIELDS, svensson=True)
    curve_t1 = curve_t0.bumped(0.0025)
    pool = Pool(balance=250_000_000, wac=0.060, net_coupon=0.055, wam_months=360, psa=100.0)

    price_t0 = static_price(pool, curve_t0)
    oas_t0 = solve_oas(pool, curve_t0, 101.25)
    oas_t1 = oas_t0 + 0.0020
    print(f"Start price: {price_t0:.4f}  OAS t0: {oas_t0 * 1e4:.1f} bp  OAS t1: {oas_t1 * 1e4:.1f} bp")

    result = attribute_pnl(pool, curve_t0, curve_t1, oas_t0, oas_t1,
                           psa_model=100.0, psa_actual=150.0, months=3)
    print(attribution_table(result))
    print(f"Ending balance: model ${result['ending_balance_model']:,.0f}  "
          f"actual ${result['ending_balance_actual']:,.0f}")

    # Prepayment-model tuning on the quarter's realised speeds.
    months = np.arange(1, 4)
    observed = np.array([0.006, 0.009, 0.011])
    fit = fit_psa(months, observed, 0.060, np.full(3, 0.055))
    print(f"\nPSA fit on realised CPRs: {fit['psa']:.0f} PSA "
          f"(RMSE {fit['rmse'] * 1e4:.2f} bp vs {fit['rmse_at_100_psa'] * 1e4:.2f} bp at 100 PSA)")


if __name__ == "__main__":
    main()
