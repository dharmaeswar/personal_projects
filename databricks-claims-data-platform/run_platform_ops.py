"""Demo: run the platform-operations checks and print a report.

Local only — no Databricks workspace or Azure subscription is called.
Writes platform_ops_report.txt / platform_ops_report.json next to this file
(local only, not pushed).
"""
import json
import os

from claims_platform.platform_ops import (
    Governance, delta_maintenance, detect_anomalies, dbu_cost, dr_readiness,
    env_parity, sla_risk, validate_cluster_policy,
)

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    gov = Governance()
    gov.add_catalog("claims", owner="data-platform")
    gov.add_schema("claims", "raw")
    gov.add_schema("claims", "curated")
    gov.add_table("claims", "raw", "claims_bronze", "bronze", owner="ingest-sp")
    gov.add_table("claims", "curated", "claims_silver", "silver", owner="ingest-sp")
    gov.add_table("claims", "curated", "claims_gold", "gold", owner="ingest-sp")
    gov.add_principal("analyst-alex", "user", groups=["analysts"])
    gov.add_principal("analysts", "group")
    gov.add_principal("ingest-sp", "service_principal")
    gov.grant("ingest-sp", "claims.raw.claims_bronze", "MODIFY")
    gov.grant("analysts", "claims.curated.claims_gold", "SELECT")

    policy = {"allowed_node_types": ["Standard_DS3_v2", "Standard_DS4_v2"],
              "max_workers": 8, "max_autotermination_minutes": 60,
              "spark_version_prefix": "14.3", "require_single_user": True}
    cluster = {"node_type_id": "Standard_DS3_v2", "num_workers": 4,
               "autotermination_minutes": 30, "spark_version": "14.3.x-gpu-ml-scala2.12",
               "data_security_mode": "SINGLE_USER"}
    report = {
        "governance": {
            "analyst_can_read_gold": gov.can_access(
                "analyst-alex", "claims.curated.claims_gold", "SELECT"),
            "analyst_can_modify_bronze": gov.can_access(
                "analyst-alex", "claims.raw.claims_bronze", "MODIFY"),
            "gold_lineage": gov.lineage("claims", "curated", "claims_gold"),
        },
        "cluster_policy_violations": validate_cluster_policy(cluster, policy),
        "delta_maintenance": delta_maintenance([
            {"name": "claims_silver", "file_count": 240,
             "days_since_optimize": 9, "days_since_vacuum": 12,
             "zorder_by": "service_date"},
            {"name": "claims_gold", "file_count": 40,
             "days_since_optimize": 2, "days_since_vacuum": 5},
        ]),
        "dbu_cost": dbu_cost([
            {"job": "claims_daily", "duration_minutes": 60, "dbus_per_hour": 10},
            {"job": "score_ml", "duration_minutes": 120, "dbus_per_hour": 4},
        ], rate_per_dbu=0.55, budget=10.0),
        "env_drift": env_parity({
            "dev": {"cluster_policy_version": "v3", "spark_version": "14.3.x",
                    "catalog": "claims", "secret_scope": "claims-kv",
                    "databricks_runtime": "14.3"},
            "staging": {"cluster_policy_version": "v2", "spark_version": "14.3.x",
                        "catalog": "claims", "secret_scope": "claims-kv",
                        "databricks_runtime": "14.3"},
            "prod": {"cluster_policy_version": "v3", "spark_version": "14.3.x",
                     "catalog": "claims", "secret_scope": "claims-kv",
                     "databricks_runtime": "14.3"}}),
        "observability": detect_anomalies([42, 44, 41, 43, 45, 42, 180]),
        "sla_risk": sla_risk([40, 45, 50, 55, 60], sla_minutes=70),
        "dr_readiness": dr_readiness({
            "rto_minutes": 120, "rpo_minutes": 15,
            "storage_replication": "GRS",
            "runbook_path": "runbooks/dr-workspace-recovery.md",
            "days_since_recovery_test": 30}),
    }
    with open(os.path.join(BASE, "platform_ops_report.json"), "w") as f:
        json.dump(report, f, indent=2)
    with open(os.path.join(BASE, "platform_ops_report.txt"), "w") as f:
        f.write("Databricks Claims Data Platform — platform operations report\n")
        f.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    main()
