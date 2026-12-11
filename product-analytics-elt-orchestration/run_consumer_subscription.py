"""End-to-end demo: consumer funnel/cohort/COGS analytics + KPI trust."""
from product_analytics.consumer_subscription import (
    KPI_DEFINITIONS, recommendation, run_consumer_analytics)


def main() -> None:
    run = run_consumer_analytics()
    print(f"Families: {run.staged_families}  Sessions staged: "
          f"{run.staged_sessions}  Quarantined: {len(run.quarantined)}")
    for q in run.quarantined:
        print(f"  quarantine {q['session_id']}: {q['reason']}")
    print("\nOnboarding funnel")
    for f in run.funnel:
        print(f"  {f['step']:<22} families={f['families']} "
              f"step_conversion={f['step_conversion']}")
    print("\nCohort retention")
    for c in run.cohorts:
        print(f"  cohort_week={c['cohort_week']} size={c['cohort_size']} "
              f"week1={c['week1_retention']} week4={c['week4_retention']}")
    print("\nEngagement + cost by activity")
    for e in run.engagement:
        print(f"  {e['activity']:<14} sessions={e['sessions']} "
              f"completion={e['completion_rate']} "
              f"cost/session=${e['cost_per_session_usd']}")
    print("\nCost of goods")
    for k in ("total_cogs_usd", "cost_per_session_usd",
              "cost_per_active_child_usd", "cost_per_subscriber_usd",
              "activation_rate", "subscription_conversion"):
        print(f"  {k}={run.cost[k]}  ({KPI_DEFINITIONS.get(k, '')})")
    print("\nQuality + reconciliation")
    for q in run.quality:
        print(f"  {q['status']}  {q['check']} (bad_rows={q['bad_rows']})")
    for r in run.reconciliation:
        print(f"  {r['status']}  {r['metric']}: mart={r['mart']} "
              f"dashboard={r['dashboard']}")
    print(f"\nRecommendation: {recommendation(run)}")


if __name__ == "__main__":
    main()
