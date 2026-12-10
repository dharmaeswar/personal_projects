"""End-to-end demo: optimize the synthetic PBM book, check the client
guarantee, forecast next-quarter volume, and write JSON/CSV reports.
"""

from __future__ import annotations

import argparse

from pbm_pricing import (
    baseline_prices,
    build_drug_table,
    check_guarantee,
    forecast_claim_volume,
    monthly_claim_volumes,
    optimize_prices,
    savings_vs_baseline,
    summarize,
    total_plan_cost_cents,
    write_price_table_csv,
    write_summary_json,
)
from pbm_pricing.data import claims_to_sqlite, spend_by_tier


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Optimize the synthetic PBM drug book and check the "
        "client guarantee.")
    parser.add_argument(
        "--guarantee-frac", type=float, default=0.95,
        help="Client guarantee as a fraction of the baseline average cost "
        "per claim (default 0.95). Lower values tighten the guarantee; "
        "below the floor-implied average the run fails loudly instead of "
        "returning a bad price.")
    args = parser.parse_args()

    drugs = build_drug_table()
    baseline = baseline_prices(drugs)
    baseline_cost = total_plan_cost_cents(drugs, baseline.to_numpy())
    baseline_avg = baseline_cost / float(drugs["claims"].sum())
    guarantee = args.guarantee_frac * baseline_avg

    result = optimize_prices(drugs, baseline_cost, guarantee)
    summary = summarize(drugs, baseline, result)

    print(f"Drugs: {len(drugs)} across {drugs['tier'].nunique()} tiers, "
          f"{int(drugs['claims'].sum()):,} claims")
    print(f"Baseline cost: ${baseline_cost / 100:,.2f} "
          f"(${baseline_avg / 100:,.2f} per claim)")
    print(f"Optimized cost: ${result.total_cost_cents / 100:,.2f} "
          f"(${result.avg_cost_per_claim_cents / 100:,.2f} per claim)")
    savings = savings_vs_baseline(baseline_cost, result.total_cost_cents)
    print(f"Savings vs baseline: ${savings['savings_dollars']:,.2f} "
          f"({savings['savings_pct']}%)")
    check = check_guarantee(result.avg_cost_per_claim_cents, guarantee)
    print(f"Client guarantee ${guarantee / 100:,.2f}/claim: "
          f"{'MET' if check['guarantee_met'] else 'MISSED'} "
          f"(headroom ${check['headroom_dollars']:,.2f})")
    print(f"Binding constraints: {', '.join(result.binding)}")

    conn = claims_to_sqlite(drugs)
    print("\nBaseline spend by tier (SQL):")
    print(spend_by_tier(conn).to_string(index=False))

    volumes = monthly_claim_volumes()
    fc = forecast_claim_volume(volumes, horizon=3)
    print(f"\nVolume forecast (OLS trend, R^2={fc['r_squared']:.3f}): "
          f"next 3 months {fc['forecast']}")

    write_summary_json(summary, "pricing_summary.json")
    write_price_table_csv(drugs, baseline, result, "price_table.csv")
    print("\nWrote pricing_summary.json and price_table.csv")


if __name__ == "__main__":
    main()
