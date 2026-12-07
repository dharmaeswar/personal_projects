"""Run the Replication Service demo (SAP AI Data Engineer pattern):
batch + streaming replication of seeded source rows into an AI-ready
lake table with PII masking, access control, audit logging and cost
metering. Writes replication_report.txt in the project root."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from spark_pipeline import replication as rep

GRANTS = {
    "data-engineer": {"lake.orders_ai_ready", "lake.customers_ai_ready"},
    "analyst": {"lake.orders_ai_ready"},
}
POLICY = {"customer_email": "mask", "customer_phone": "hash"}


def main():
    rows = rep.seed_source_rows()
    landed, quarantined, log, cost = rep.replicate_batch(
        rows, POLICY, GRANTS, "data-engineer")
    plan = rep.partition_plan(sum(len(str(r)) for r in landed))
    job = rep.spark_connect_job("orders-replication", "replication.run",
                                mode="batch")
    batches = [rows[:24], rows[24:]]
    stream = rep.replicate_stream(batches, POLICY, GRANTS, "data-engineer")

    report = {
        "source_rows": len(rows),
        "batch_landed": len(landed),
        "batch_quarantined": len(quarantined),
        "quarantine_reasons": sorted({r for q in quarantined for r in q["reasons"]}),
        "masked_sample": landed[0]["customer_email"] if landed else None,
        "audit_events": len(log),
        "batch_cost_usd": cost["total_usd"],
        "stream_landed": len(stream["landed"]),
        "stream_quarantined": len(stream["quarantined"]),
        "stream_cost_usd": stream["total_cost"]["total_usd"],
        "partition_plan": plan,
        "spark_connect_job": job["job_name"],
        "job_status": job["status"],
    }
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "replication_report.txt")
    with open(out, "w") as fh:
        fh.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
