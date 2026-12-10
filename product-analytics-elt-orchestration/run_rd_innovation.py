"""End-to-end demo: R&D innovation ELT -> KPI mart + quality report."""
from product_analytics.rd_innovation import CATALOG, run_innovation_elt


def main() -> None:
    run = run_innovation_elt()
    print(f"Staged trials: {run.staged_trials}  "
          f"Quarantined: {len(run.quarantined)}")
    for q in run.quarantined:
        print(f"  quarantine {q['trial_id']}: {q['reason']}")
    print("\nmart_innovation_kpis")
    for row in run.kpis:
        print(f"  {row['category']:<14} trials={row['trials']} "
              f"passed={row['passed_trials']} pass_rate={row['pass_rate']} "
              f"avg_cycle_days={row['avg_cycle_days']} "
              f"cost_per_passed=${row['cost_per_passed_trial_usd']}")
    print("\nQuality checks")
    for c in run.quality:
        print(f"  {c['status']}  {c['check']} (bad_rows={c['bad_rows']})")
    print(f"\nCatalog: {CATALOG['mart_innovation_kpis']}")


if __name__ == "__main__":
    main()
