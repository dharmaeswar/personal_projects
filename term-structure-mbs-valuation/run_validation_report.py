"""Run the full model validation battery and write the validation report.

Run:  python run_validation_report.py
Writes output/validation_report.txt and output/validation_report.json.
"""

from __future__ import annotations

import os

from run_valuation import MATURITIES, YIELDS
from term_structure_mbs import (
    HullWhiteModel,
    Pool,
    fit_nelson_siegel,
    validate_pool,
    write_report,
)

# A short realised-CPR history (synthetic) so the backtest check runs.
FORECAST_CPR = [0.045, 0.052, 0.058, 0.061, 0.055, 0.049]
ACTUAL_CPR = [0.047, 0.050, 0.060, 0.059, 0.056, 0.051]


def main() -> None:
    curve, rmse = fit_nelson_siegel(MATURITIES, YIELDS, svensson=True)
    pool = Pool(balance=250_000_000, wac=0.060, net_coupon=0.055,
                wam_months=360, psa=100.0)
    model = HullWhiteModel(curve, a=0.10, sigma=0.008)
    result = validate_pool(pool, curve, model, target_price=101.25,
                           forecast_cpr=FORECAST_CPR, actual_cpr=ACTUAL_CPR)
    os.makedirs("output", exist_ok=True)
    paths = write_report(result, "output/validation_report.txt")
    print(f"Findings: {result['passed']} passed, {result['failed']} failed")
    print(f"Verdict: {'FIT FOR USE' if result['fit_for_use'] else 'NOT FIT FOR USE'}")
    print(f"Wrote {paths['text']}")
    print(f"Wrote {paths['json']}")


if __name__ == "__main__":
    main()
