"""Demo runner: build a small platform state and publish the report.

Runs the whole platform end to end on synthetic, seeded data: register
metrics, catalog tables, record DBU usage, onboard a team, answer a few
questions, and run the refresh DAG. Writes platform_report.txt and
platform_report.json next to this file.
"""

import json
import os
import random

from db_platform.assistant import Assistant, evaluate
from db_platform.cost import CostObservability
from db_platform.dag import platform_refresh_dag
from db_platform.metadata import MetadataCatalog, Table
from db_platform.metrics import Metric, MetricRegistry
from db_platform.onboarding import GoldenPath, starter_pipeline

HERE = os.path.dirname(os.path.abspath(__file__))


def build_demo_state(seed=42):
    rng = random.Random(seed)
    registry = MetricRegistry()
    registry.register(Metric("monthly_revenue", "sum(paid_amount)", "month",
                             "dharma", ["gold.daily_revenue"], certified=True,
                             description="Revenue recognised per month."))
    registry.register(Metric("daily_orders", "count(order_id)", "day",
                             "dharma", ["silver.orders"], certified=False,
                             description="Orders per day, not yet certified."))
    registry.register(Metric("customer_count", "count(customer_id)", "month",
                             "dharma", ["dim.customer"], certified=True,
                             description="Customers per month."))
    catalog = MetadataCatalog()
    catalog.register(Table("gold.daily_revenue", owner="dharma",
                           description="Daily revenue by region and category.",
                           tags=["finance", "gold"], upstream=["silver.orders"],
                           certified_metrics=["monthly_revenue"]))
    catalog.register(Table("silver.orders", owner="dharma",
                           description="Cleaned orders.", tags=["silver"],
                           upstream=["bronze.orders"]))
    catalog.register(Table("bronze.orders", owner="",
                           description="Raw orders.", tags=["bronze"]))
    catalog.register(Table("dim.customer", owner="dharma",
                           description="Customer dimension.", tags=["pii"],
                           contains_pii=True))
    cost = CostObservability()
    for workspace, cluster, job in [
        ("analytics", "cluster-a", "nightly_revenue"),
        ("analytics", "cluster-a", "nightly_revenue"),
        ("analytics", "cluster-b", "ad_hoc"),
        ("ml", "cluster-c", "train_model"),
        ("ml", "cluster-idle", "idle_probe"),
    ]:
        dbus = round(rng.uniform(5, 200), 1)
        cost.record(workspace, cluster, job, dbus, round(dbus * 0.40, 2),
                    queries=rng.randint(0, 50))
    team = GoldenPath("Growth Analytics")
    team.complete("workspace_access")
    team.complete("catalog_grants")
    team.complete("cluster_policy")
    return registry, catalog, cost, team


def main():
    registry, catalog, cost, team = build_demo_state()
    assistant = Assistant(registry, catalog)
    cases = [
        ("What is our monthly revenue?", "monthly_revenue"),
        ("How many daily orders did we get?", None),  # uncertified: refused
        ("What is the customer count?", None),  # PII source: refused
        ("How many unicorns do we have?", None),  # no metric: refused
    ]
    passed, total, failures = evaluate(assistant, cases)
    dag = platform_refresh_dag()
    dag_order = dag.order()
    executed = dag.run("demo-run-1")
    budgets = {"analytics": 100.0, "ml": 100.0}
    report = {
        "metrics_registered": len(registry),
        "metrics_certified": len(registry.certified()),
        "registry_problems": registry.check(),
        "tables_cataloged": len(catalog),
        "catalog_problems": catalog.check(),
        "trust_scores": {name: catalog.trust_score(name)
                         for name in ["gold.daily_revenue", "silver.orders",
                                      "bronze.orders", "dim.customer"]},
        "total_dbus": cost.total_dbus(),
        "total_cost_usd": cost.total_cost(),
        "cost_by_workspace": cost.by_workspace(),
        "top_spenders": cost.top_spenders(),
        "budget_alerts": cost.budget_check(budgets),
        "idle_clusters": cost.idle_clusters(),
        "team": team.report(),
        "starter_pipeline": starter_pipeline("Growth Analytics",
                                             "bronze.events",
                                             "gold.daily_revenue"),
        "assistant_eval": {"passed": passed, "total": total,
                           "failures": failures},
        "refresh_dag_order": dag_order,
        "refresh_dag_executed": executed,
    }
    with open(os.path.join(HERE, "platform_report.json"), "w") as f:
        json.dump(report, f, indent=2)
    lines = [
        "Databricks Metrics & Metadata Platform — demo report",
        "Metrics registered: %d (%d certified)" % (len(registry), len(registry.certified())),
        "Registry problems: %s" % (registry.check() or "none"),
        "Tables cataloged: %d" % len(catalog),
        "Catalog problems: %s" % (catalog.check() or "none"),
        "Trust scores: %s" % report["trust_scores"],
        "Total DBUs: %.1f, total cost: $%.2f" % (cost.total_dbus(), cost.total_cost()),
        "Cost by workspace: %s" % report["cost_by_workspace"],
        "Top spenders: %s" % report["top_spenders"],
        "Budget alerts: %s" % (report["budget_alerts"] or "none"),
        "Idle clusters: %s" % (report["idle_clusters"] or "none"),
        "Team readiness: %.0f%% (next: %s)" % (team.readiness() * 100, team.next_step()),
        "Assistant eval: %d/%d passed" % (passed, total),
        "Refresh DAG order: %s" % ", ".join(dag_order),
    ]
    with open(os.path.join(HERE, "platform_report.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
