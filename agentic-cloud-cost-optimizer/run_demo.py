"""Demo: 30 days of synthetic billing + telemetry for three services.

One service spikes on day 21, one resource idles all month, and a few rows
arrive untagged — the agent finds all three and prices the fixes.
"""

import random

from cost_optimizer.agent import OptimizerAgent
from cost_optimizer.telemetry import cost_per_transaction

SERVICES = {
    "audience-api": {"base": 120.0, "team": "seam", "resources": ["api-1", "api-2"]},
    "measurement-etl": {"base": 90.0, "team": "seam", "resources": ["etl-1"]},
    "identity-graph": {"base": 60.0, "team": "platform", "resources": ["graph-1", "graph-2"]},
}


def build_rows(seed=7):
    rng = random.Random(seed)
    rows = []
    for day in range(1, 31):
        date = "2026-11-%02d" % day
        for service, spec in SERVICES.items():
            cost = spec["base"] * rng.uniform(0.9, 1.1)
            if service == "audience-api" and day == 21:
                cost = spec["base"] * 3.4  # retry storm after a deploy
            rows.append({
                "service": service,
                "date": date,
                "resource_id": spec["resources"][day % len(spec["resources"])],
                "team": spec["team"],
                "cost_usd": round(cost, 2),
                "tags": {"team": spec["team"], "cost-center": "cc-4100",
                         "environment": "prod"},
            })
    rows.append({"service": "audience-api", "date": "2026-11-15",
                 "resource_id": "api-1", "team": "seam", "cost_usd": 45.0,
                 "tags": {"team": "seam"}})  # untagged: no cost-center/environment
    rows.append({"service": "measurement-etl", "date": "2026-11-15",
                 "resource_id": "etl-1", "team": "seam", "cost_usd": -5.0,
                 "tags": {"team": "seam", "cost-center": "cc-4100",
                          "environment": "prod"}})  # quarantined: negative cost
    return rows


def build_samples(seed=7):
    rng = random.Random(seed)
    samples = []
    for day in range(1, 31):
        for resource, cpu, mem in (("api-1", 62, 55), ("api-2", 58, 51),
                                   ("etl-1", 44, 40), ("graph-1", 8, 12),
                                   ("graph-2", 71, 60)):
            samples.append({
                "resource_id": resource,
                "timestamp": "2026-11-%02dT12:00:00Z" % day,
                "cpu_pct": round(cpu * rng.uniform(0.9, 1.1), 1),
                "mem_pct": round(mem * rng.uniform(0.9, 1.1), 1),
                "requests": 120000 if resource.startswith("api") else 40000,
            })
    return samples


def main():
    rows = build_rows()
    samples = build_samples()
    report = OptimizerAgent().plan(rows, samples, monthly_budget_usd=9000)
    print("ingest: %d accepted, %d quarantined (rate %.3f, flagged=%s)"
          % (report["ingest"]["accepted_count"], report["ingest"]["quarantined_count"],
             report["ingest"]["quarantine_rate"], report["ingest"]["flagged"]))
    print("anomalies: %d" % len(report["anomalies"]))
    for item in report["anomalies"]:
        print("  %s: $%s vs $%s expected (%sx, %s)"
              % (item["date"], item["actual_usd"], item["expected_usd"],
                 item["ratio"], item["severity"]))
    print("underutilised: %s"
          % [item["resource_id"] for item in report["underutilised"]])
    print("chargeback by team: %s; untagged $%s (%.1f%%)"
          % (report["chargeback"]["by_team"], report["chargeback"]["untagged_usd"],
             report["chargeback"]["untagged_share"] * 100))
    print("forecast monthly run rate: $%s (trend $%s/day)"
          % (report["forecast"]["monthly_run_rate_usd"],
             report["forecast"]["trend_per_day_usd"]))
    print("cost per transaction (audience-api): $%s"
          % cost_per_transaction(120.0 * 30, 120000 * 30))
    print("recommendations (%d), total estimated monthly savings: $%s"
          % (len(report["recommendations"]),
             report["total_estimated_monthly_savings_usd"]))
    for rec in report["recommendations"]:
        print("  - %s | saves $%s | runbook %s"
              % (rec["title"], rec["estimated_monthly_savings_usd"], rec["runbook_id"]))


if __name__ == "__main__":
    main()
