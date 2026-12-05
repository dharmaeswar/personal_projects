"""Demo: governance, platform administration, and migration checks.

Runs the new Abbott Commercial Data Engineer modules against a small
synthetic commercial dataset and writes work/platform_report.json +
work/platform_report.txt (local files, not pushed).
"""

import json
from datetime import date
from pathlib import Path

from fabric_hedis.governance import DataStandard, GovernanceRegistry
from fabric_hedis.integration import (
    SourceRegistry, apply_transforms, azure_sql_staging_ddl,
    validate_migration)
from fabric_hedis.platform_admin import (
    AccessControl, check_capacity, dr_readiness, environment_parity,
    gateway_status)

WORK = Path(__file__).resolve().parent / "work"


def main():
    report = {}

    # Governance: standards, steward, retention, change control.
    gov = GovernanceRegistry()
    gov.add_standard(DataStandard("silver_claims", "member_id", "not_null"))
    gov.add_standard(DataStandard("silver_claims", "paid_amount", "range",
                                  [0, 100000]))
    gov.assign_steward("silver_claims", "commercial data steward")
    rows = [{"member_id": "M001", "paid_amount": 250},
            {"member_id": None, "paid_amount": 120},
            {"member_id": "M003", "paid_amount": -40}]
    problems = [p for r in rows for p in gov.validate_row("silver_claims", r)]
    gov.propose_change("CHG-1", "raise bronze retention to 120 days",
                       "engineer")
    gov.approve_change("CHG-1", "steward")
    gov.apply_change("CHG-1", "engineer")
    report["governance"] = {
        "standards": len(gov.standards),
        "steward": gov.steward_for("silver_claims"),
        "row_problems": problems,
        "bronze_retention_due": gov.retention_due(
            "bronze", date(2026, 1, 1), date(2026, 4, 2)),
        "change_status": gov.changes["CHG-1"]["status"],
        "audit_entries": len(gov.audit_trail()),
    }

    # Platform administration: capacity, gateway, access, DR, parity.
    capacity_problems = check_capacity({"name": "ep-capacity", "sku": "F64",
                                        "usage_pct": 62})
    gw = gateway_status({"online": True, "errors_24h": 0})
    ac = AccessControl()
    ac.add_group("data-engineers", ["alice", "bob"])
    ac.add_service_principal("fabric-pipeline-sp")
    ac.grant("group:data-engineers", "ep-commercial", "Contributor")
    ac.grant("sp:fabric-pipeline-sp", "ep-commercial", "Admin")
    dr_gaps = dr_readiness({"rto_hours": 4, "rpo_hours": 1,
                            "backup_enabled": True,
                            "geo_redundant_storage": True,
                            "last_recovery_test_days_ago": 30,
                            "runbook_present": True})
    drift = environment_parity({
        "prod": {"capacity_sku": "F64", "region": "Central US",
                 "gateway": "gw-prod"},
        "dev": {"capacity_sku": "F2", "region": "Central US",
                "gateway": "gw-prod"},
        "staging": {"capacity_sku": "F64", "region": "Central US",
                    "gateway": "gw-prod"}})
    report["platform_admin"] = {
        "capacity_problems": capacity_problems,
        "gateway": gw,
        "alice_can_contribute": ac.can_access("alice", "ep-commercial",
                                              "Contributor"),
        "carol_can_contribute": ac.can_access("carol", "ep-commercial",
                                              "Contributor"),
        "dr_gaps": dr_gaps,
        "env_drift": drift,
    }

    # Integration: sources, transforms, migration validation, staging DDL.
    reg = SourceRegistry()
    reg.register("payer-sftp", "sftp", {"host": "sftp.example"})
    reg.register("claims-sql", "azure_sql", {"server": "sql.example"})
    source = [{"id": 1, "amount": "100"}, {"id": 2, "amount": "200"}]
    target = [apply_transforms(r, [("amount", "cast", "int")])
              for r in source]
    ok, mig = validate_migration(
        [{"id": r["id"], "amount": int(r["amount"])} for r in source],
        target, ["id", "amount"])
    ddl = azure_sql_staging_ddl(
        "stg_claims",
        [("claim_id", "NVARCHAR(50)"), ("paid_amount", "DECIMAL(18,2)")])
    report["integration"] = {
        "sources": sorted(reg.sources),
        "azure_sql_sources": reg.sources_of_kind("azure_sql"),
        "migration_ok": ok,
        "migration": {k: mig[k] for k in
                      ("source_rows", "target_rows", "counts_match",
                       "checksums_match")},
        "staging_ddl_lines": len(ddl.splitlines()),
    }

    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "platform_report.json").write_text(json.dumps(report, indent=2))
    lines = ["Fabric platform report — Abbott Commercial Data Engineer",
             "governance: %d standards, steward %s, %d row problems"
             % (report["governance"]["standards"],
                report["governance"]["steward"],
                len(report["governance"]["row_problems"])),
             "change CHG-1: %s; audit entries: %d"
             % (report["governance"]["change_status"],
                report["governance"]["audit_entries"]),
             "capacity problems: %s; gateway: %s"
             % (report["platform_admin"]["capacity_problems"] or "none",
                report["platform_admin"]["gateway"]),
             "DR gaps: %s"
             % (report["platform_admin"]["dr_gaps"] or "none"),
             "env drift: %s"
             % (report["platform_admin"]["env_drift"] or "none"),
             "migration ok: %s (%d source rows, %d target rows)"
             % (report["integration"]["migration_ok"],
                report["integration"]["migration"]["source_rows"],
                report["integration"]["migration"]["target_rows"])]
    (WORK / "platform_report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return report


if __name__ == "__main__":
    main()
