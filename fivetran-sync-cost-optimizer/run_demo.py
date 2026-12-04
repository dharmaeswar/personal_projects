"""End-to-end demo: seed a small managed-ELT platform, price it, optimize
it, check sync health and data quality, and govern PII.

Run:  python run_demo.py
Writes: sync_cost_report.txt and sync_cost_report.json next to this file.
"""

import json
from datetime import datetime, timedelta

from sync_cost import (
    Connector, Registry, TableSync, platform_cost_usd, optimize,
    SyncHealth, SyncRun, CustomIngestion, FakeSourceApi, SourceRecord,
    AccessPolicy, classify_columns, run_quality_checks,
)

NOW = datetime(2026, 12, 4, 12, 0, 0)


def seed_registry() -> Registry:
    registry = Registry()
    registry.add(Connector(
        name="salesforce_crm", source_type="saas", tables=[
            TableSync(name="accounts", row_count=120_000,
                      change_rate_per_sync=0.002, sync_mode="incremental",
                      sync_frequency_minutes=60,
                      columns=["id", "name", "email", "phone", "updated_at"],
                      pii_columns=["email", "phone"]),
            TableSync(name="opportunities", row_count=45_000,
                      change_rate_per_sync=0.01, sync_mode="incremental",
                      sync_frequency_minutes=60,
                      columns=["id", "account_id", "amount", "stage",
                               "updated_at"]),
            # Slow-changing reference table synced every 15 minutes: the
            # cost driver this demo is built to catch.
            TableSync(name="territories", row_count=800,
                      change_rate_per_sync=0.001, sync_mode="full",
                      sync_frequency_minutes=15,
                      columns=["id", "region", "manager", "updated_at"]),
        ]))
    registry.add(Connector(
        name="app_postgres", source_type="database", tables=[
            TableSync(name="conversations", row_count=2_400_000,
                      change_rate_per_sync=0.02, sync_mode="incremental",
                      sync_frequency_minutes=30,
                      columns=["id", "business_id", "channel", "created_at",
                               "updated_at"]),
            TableSync(name="messages", row_count=18_000_000,
                      change_rate_per_sync=0.03, sync_mode="incremental",
                      sync_frequency_minutes=30,
                      columns=["id", "conversation_id", "body", "sent_at",
                               "updated_at"]),
        ]))
    registry.add(Connector(
        name="ad_platform", source_type="api", tables=[
            TableSync(name="campaign_spend", row_count=95_000,
                      change_rate_per_sync=0.05, sync_mode="incremental",
                      sync_frequency_minutes=360,
                      columns=["id", "campaign_id", "spend", "date",
                               "updated_at"]),
        ]))
    return registry


def seed_health() -> SyncHealth:
    health = SyncHealth()
    base = NOW - timedelta(days=2)
    for i in range(6):
        start = base + timedelta(hours=i * 4)
        health.record(SyncRun(
            connector="salesforce_crm", table="accounts",
            started_at=start, finished_at=start + timedelta(minutes=4),
            status="succeeded", rows_synced=240))
    # One failed run, then a recovery run, on the big table.
    fail_start = base + timedelta(hours=20)
    health.record(SyncRun(
        connector="app_postgres", table="messages",
        started_at=fail_start, finished_at=fail_start + timedelta(minutes=9),
        status="failed", rows_synced=0,
        error="source connection reset during extract"))
    ok_start = fail_start + timedelta(minutes=30)
    health.record(SyncRun(
        connector="app_postgres", table="messages",
        started_at=ok_start, finished_at=ok_start + timedelta(minutes=11),
        status="succeeded", rows_synced=540_000))
    return health


def main() -> dict:
    registry = seed_registry()
    health = seed_health()

    cost = platform_cost_usd(registry)
    recommendations = optimize(
        registry,
        unused_columns={("salesforce_crm", "accounts"): ["phone"]},
        idle_days={("ad_platform", "campaign_spend"): 41},
    )
    total_saving = round(
        sum(r.monthly_saving_usd for r in recommendations), 2)
    breaches = health.sla_breaches(
        {("salesforce_crm", "accounts"): 120,
         ("app_postgres", "messages"): 60}, NOW)

    # Custom ingestion fallback: a source with no managed connector.
    source = FakeSourceApi([
        SourceRecord("lead-1", "2026-12-03T09:00:00",
                     {"name": "Acme Auto", "email": "ops@acme.example"}),
        SourceRecord("lead-2", "2026-12-03T10:30:00",
                     {"name": "Bright Salon", "email": "hi@bright.example"}),
        SourceRecord("", "2026-12-03T11:00:00", {"name": "Bad Row"}),
        SourceRecord("lead-1", "2026-12-03T12:00:00",
                     {"name": "Acme Auto", "email": "ops@acme.example"}),
    ])
    ingestion = CustomIngestion(source)
    ingest_result = ingestion.run(watermark=None)

    # Data quality on the accounts table as landed.
    landed = [
        {"id": 1, "email": "a@example.com", "updated_at": "2026-12-04T11:00:00"},
        {"id": 2, "email": None, "updated_at": "2026-12-04T11:30:00"},
        {"id": 3, "email": "c@example.com", "updated_at": "2026-12-04T10:00:00"},
    ]
    quality = run_quality_checks(landed, {
        "completeness": {"email": 0.05},
        "uniqueness": ["id"],
        "freshness": {"column": "updated_at", "max_age_minutes": 1440},
        "schema": ["id", "email", "updated_at"],
    }, NOW)

    pii = classify_columns(["id", "name", "email", "phone", "updated_at"])
    policy = AccessPolicy({
        "analyst": {"accounts": ["id", "name", "updated_at"]},
        "data-engineer": {"accounts": ["*"]},
    })

    report = {
        "generated_at": NOW.isoformat(),
        "platform_cost_usd": cost,
        "recommendations": [r.as_dict() for r in recommendations],
        "total_projected_monthly_saving_usd": total_saving,
        "sync_health": health.summary(),
        "sla_breaches": breaches,
        "custom_ingestion": ingest_result.as_dict(),
        "data_quality": [c.as_dict() for c in quality],
        "pii_classification": pii,
        "access_policy": policy.as_dict(),
    }

    lines = [
        "Fivetran Sync Cost Optimizer — demo report",
        f"Generated: {NOW.isoformat()}",
        "",
        f"Platform cost: ${cost['total_cost_usd']:,.2f}/month "
        f"({cost['total_mar']:,} monthly active rows)",
        f"Projected saving: ${total_saving:,.2f}/month from "
        f"{len(recommendations)} recommendations",
        "",
        "Recommendations:",
    ]
    for rec in recommendations:
        lines.append(
            f"  - [{rec.connector}/{rec.table}] {rec.action} "
            f"(saves ${rec.monthly_saving_usd:,.2f}/mo, risk {rec.risk})")
    lines += [
        "",
        f"Sync health: {health.summary()}",
        f"SLA breaches: {len(breaches)}",
    ]
    for breach in breaches:
        lines.append(
            f"  - {breach['connector']}/{breach['table']}: "
            f"{breach['status']} (SLA {breach['sla_minutes']} min, "
            f"staleness {breach['staleness_minutes']} min)")
    lines += [
        "",
        f"Custom ingestion: {ingest_result.as_dict()}",
        "Data quality:",
    ]
    for check in quality:
        mark = "PASS" if check.passed else "FAIL"
        lines.append(f"  - [{mark}] {check.check} {check.column or ''}: "
                     f"{check.measured}")
    lines += [
        "",
        f"PII classification: {pii}",
        f"Access policy: {policy.as_dict()}",
    ]
    text = "\n".join(lines) + "\n"
    with open("sync_cost_report.txt", "w") as f:
        f.write(text)
    with open("sync_cost_report.json", "w") as f:
        json.dump(report, f, indent=2)
    print(text)
    return report


if __name__ == "__main__":
    main()
