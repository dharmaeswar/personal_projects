"""End-to-end pipeline: bronze -> silver -> gold + masking + lineage.

Writes output/report.json and prints a summary. Pure Python, no cluster.
"""

import json
import os

from fde_lakehouse import (generate, Lakehouse, bronze_to_silver,
                           silver_to_gold, reconcile, AccessControl, Lineage)

OUT = os.path.join(os.path.dirname(__file__), "output")
USER = "dharmaeswar"


def main():
    agents, brokers, commissions, distribution = generate()
    lh = Lakehouse()
    lineage = Lineage()

    lh.table("bronze", "commissions").write(
        commissions, "ingest", USER, "synthetic seed 42")
    lineage.record("ingest", "bronze.commissions", "synthetic seed 42",
                   "raw load", USER, len(commissions), len(commissions))

    agent_ids = {a["agent_id"] for a in agents}
    clean, quarantined = bronze_to_silver(commissions, agent_ids)
    lh.table("silver", "commissions").write(clean, "cleanse", USER,
                                            "bronze.commissions")
    lh.table("silver", "quarantine").write(quarantined, "quarantine", USER,
                                           "bronze.commissions")
    lineage.record("cleanse", "silver.commissions", "bronze.commissions",
                   "dedup + quarantine", USER, len(commissions), len(clean))

    gold = silver_to_gold(clean, distribution)
    for name, rows in gold.items():
        lh.table("gold", name).write(rows, "aggregate", USER,
                                     "silver.commissions")
    lineage.record("aggregate", "gold.by_broker", "silver.commissions",
                   "groupBy broker", USER, len(clean), len(gold["by_broker"]))

    rec = reconcile(len(commissions), len(clean), len(quarantined))

    ac = AccessControl()
    masked = ac.read_agents(agents, "analyst", USER)
    assert "@" in masked[0]["email"] and "agent001" not in masked[0]["email"]

    report = {
        "bronze_rows": len(commissions),
        "clean_rows": len(clean),
        "quarantined_rows": len(quarantined),
        "quarantine_reasons": sorted({q["quarantine_reason"] for q in quarantined}),
        "reconciliation": rec,
        "gold_tables": {k: len(v) for k, v in gold.items()},
        "total_commission": round(sum(r["total_commission"] for r in gold["by_month"]), 2),
        "lineage": lineage.audit_summary(),
        "audit_events": len(ac.audit),
        "tables": lh.list_tables(),
    }
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "report.json"), "w") as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    main()
