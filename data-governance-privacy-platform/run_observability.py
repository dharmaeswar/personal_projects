"""End-to-end demo: data observability over three governed pipelines.

Seeds fixed pipeline runs for the platform's own datasets — members
(healthy), transactions (stale + volume anomaly), loan_applications
(schema drift + a failed run) — and evaluates them against registered
SLAs at a fixed "now". Writes observability_report.txt and
observability_report.json next to this file.

All data is synthetic and seeded in code. No real company or customer
data appears anywhere, and nothing here touches a real orchestrator.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Dict

from governance.observability import (
    DatasetSLA,
    ObservabilityMonitor,
    PipelineRun,
)

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = datetime(2026, 12, 8, 12, 0)


def seed_runs() -> list:
    return [
        PipelineRun("ingest_members", "members", "Snowflake",
                    rows=120_000,
                    started_at=NOW - timedelta(hours=2),
                    finished_at=NOW - timedelta(hours=1, minutes=50),
                    status="succeeded",
                    columns=("member_id", "full_name", "email", "phone",
                             "date_of_birth", "ssn")),
        PipelineRun("ingest_transactions", "transactions", "S3",
                    rows=41_000,
                    started_at=NOW - timedelta(hours=30),
                    finished_at=NOW - timedelta(hours=29, minutes=30),
                    status="succeeded",
                    columns=("txn_id", "account_number", "amount",
                             "txn_date")),
        PipelineRun("build_loan_applications", "loan_applications",
                    "Snowflake", rows=8_400,
                    started_at=NOW - timedelta(hours=5),
                    finished_at=NOW - timedelta(hours=4, minutes=40),
                    status="succeeded",
                    columns=("application_id", "full_name", "ssn",
                             "credit_score", "income", "state",
                             "employment_status")),
        PipelineRun("build_loan_applications", "loan_applications",
                    "Snowflake", rows=0,
                    started_at=NOW - timedelta(hours=3),
                    finished_at=NOW - timedelta(hours=3),
                    status="failed",
                    columns=("application_id", "full_name", "ssn",
                             "credit_score", "income", "state",
                             "employment_status")),
    ]


def build_demo() -> Dict[str, object]:
    monitor = ObservabilityMonitor()
    monitor.register_sla(DatasetSLA(
        "members", max_freshness_hours=6,
        expected_rows_min=100_000, expected_rows_max=150_000,
        expected_columns=("member_id", "full_name", "email", "phone",
                          "date_of_birth", "ssn")))
    monitor.register_sla(DatasetSLA(
        "transactions", max_freshness_hours=12,
        expected_rows_min=80_000, expected_rows_max=120_000,
        expected_columns=("txn_id", "account_number", "amount", "txn_date")))
    monitor.register_sla(DatasetSLA(
        "loan_applications", max_freshness_hours=6,
        expected_rows_min=5_000, expected_rows_max=12_000,
        expected_columns=("application_id", "full_name", "ssn",
                          "credit_score", "income", "state")))
    evaluation = monitor.evaluate(seed_runs(), NOW)
    alerts = monitor.alerts(evaluation)
    lines = ["Data observability — pipeline health at 2026-12-08 12:00"]
    for name in sorted(evaluation):
        result = evaluation[name]
        lines.append(f"{name}: health {result['health_score']}/100 "
                     f"({result['run_count']} runs)")
        for check in result["checks"]:
            mark = "PASS" if check["passed"] else "FAIL"
            lines.append(f"  [{mark}] {check['check']}: {check['detail']}")
    lines.append("")
    lines.append(f"alerts: {len(alerts)}")
    for alert in alerts:
        lines.append(f"  [{alert['severity']}] {alert['dataset']} "
                     f"{alert['check']}: {alert['detail']}")
    lines.append("")
    report = {"evaluated_at": NOW.isoformat(), "evaluation": evaluation,
              "alerts": alerts}
    text = "\n".join(lines)
    with open(os.path.join(HERE, "observability_report.txt"), "w") as fh:
        fh.write(text + "\n")
    with open(os.path.join(HERE, "observability_report.json"), "w") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(text)
    return report


if __name__ == "__main__":
    build_demo()
