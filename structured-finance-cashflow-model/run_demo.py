"""Demo: run the base case, all named scenarios, sensitivity bumps, and
write the Excel cash-flow workbook to output/structured_finance_cashflows.xlsx.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sf_cashflow.pool import PoolParams
from sf_cashflow.scenarios import run_scenario, run_all_scenarios, sensitivity
from sf_cashflow.report import text_summary, write_excel_workbook

BASE = PoolParams(balance=100_000_000.0, wac=0.065, term_months=360,
                  psa=100.0, cdr=0.02, recovery=0.40)


def main():
    base_schedule, base = run_scenario("base", BASE)
    print(text_summary(base))
    print()
    summaries = run_all_scenarios(BASE)
    for name, s in summaries.items():
        breach = s["first_trigger_breach_month"] or "none"
        print(f"{name:22s} loss ${s['cumulative_loss']:>12,.0f}  "
              f"C cash ${s['tranches']['C']['total_cash']:>12,.0f}  "
              f"breach month {breach}")
    print()
    print("Sensitivity (C tranche cash, first-loss piece):")
    for label, row in sensitivity(BASE).items():
        print(f"  {label:16s} loss ${row['cumulative_loss']:>12,.0f}  "
              f"C cash ${row['tranche_C_cash']:>12,.0f}  "
              f"breach {row['first_breach_month'] or 'none'}")

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "output")
    os.makedirs(out_dir, exist_ok=True)
    xlsx = os.path.join(out_dir, "structured_finance_cashflows.xlsx")
    write_excel_workbook(base_schedule, summaries, xlsx)
    print(f"\nExcel workbook written: {xlsx}")


if __name__ == "__main__":
    main()
