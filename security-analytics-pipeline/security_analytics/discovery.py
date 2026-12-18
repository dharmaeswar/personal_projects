"""Resource and application discovery inventory (added Dec 18, 2026).

Built for a Data Engineer I role on a security-tools foundation team
whose product provides resource/application discovery data for security
reviews, threat modeling and detection, access control and incident
response. This module models that shape locally, in plain Python + SQL
(sqlite3, standard library only):

- Ingest discovery records from several synthetic sources (cloud
  inventory, code/hosting inventory, identity/access inventory), each
  describing resources and applications with owner, environment,
  data-classification and last-seen fields.
- Normalize into one governed inventory schema: the same resource seen
  by two sources collapses to one row (dedupe on a canonical key),
  keeping every source sighting for lineage.
- Quarantine records that fail governance rules (missing owner,
  unknown classification, malformed resource id) with a reason,
  instead of dropping them silently -- confidential-data handling
  starts with knowing what you have and who owns it.
- Serve the datasets security customers ask for: owner coverage,
  confidential resources without an owner, stale (not seen recently)
  resources, orphaned applications, and an access-review extract.

All data is synthetic and seeded. No real resource, application,
account or owner is described, and no AWS service (EMR, Glue, Athena,
Redshift, S3, SNS, SQS, Airflow) is used or claimed: SQLite stands in
for the warehouse and each step names the production step it mirrors
(ingest -> S3/Glue landing, normalize -> Spark/EMR transform,
serve -> Athena/Redshift query layer).
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

CLASSIFICATIONS = ("public", "internal", "confidential", "highly_confidential")
ENVIRONMENTS = ("prod", "staging", "dev")
SOURCES = ("cloud_inventory", "code_inventory", "access_inventory")
STALE_DAYS = 30
AS_OF = date(2026, 12, 18)


def synthetic_discovery_records() -> list[dict]:
    """Seeded discovery sightings from three sources, with planted flaws.

    24 sightings: 18 distinct resources/applications, 3 duplicate
    sightings of the same resource from a second source, and 3 records
    that must be quarantined (missing owner, unknown classification,
    malformed id). 4 resources are stale (last seen > 30 days ago)
    and 2 applications are orphaned (no owner team after quarantine
    rules are applied to their only sighting is NOT how orphans work --
    see orphaned_applications: owner present but team dissolved).
    """
    rows = [
        # resource_id, kind, name, owner, env, classification, source, last_seen, team_active
        ("res-001", "application", "checkout-api", "payments", "prod", "confidential", "cloud_inventory", "2026-12-17", 1),
        ("res-001", "application", "checkout-api", "payments", "prod", "confidential", "code_inventory", "2026-12-16", 1),
        ("res-002", "datastore", "orders-db", "payments", "prod", "highly_confidential", "cloud_inventory", "2026-12-17", 1),
        ("res-003", "application", "search-ui", "discovery", "prod", "internal", "cloud_inventory", "2026-12-15", 1),
        ("res-003", "application", "search-ui", "discovery", "prod", "internal", "access_inventory", "2026-12-14", 1),
        ("res-004", "queue", "events-queue", "platform", "prod", "internal", "cloud_inventory", "2026-12-17", 1),
        ("res-005", "application", "legacy-billing", "billing", "prod", "confidential", "code_inventory", "2026-10-01", 0),
        ("res-006", "datastore", "billing-archive", "billing", "prod", "highly_confidential", "cloud_inventory", "2026-09-20", 0),
        ("res-007", "application", "recommendations", "discovery", "prod", "internal", "cloud_inventory", "2026-12-16", 1),
        ("res-008", "bucket", "media-assets", "platform", "prod", "public", "cloud_inventory", "2026-12-17", 1),
        ("res-009", "application", "fraud-checks", "risk", "prod", "confidential", "access_inventory", "2026-12-15", 1),
        ("res-009", "application", "fraud-checks", "risk", "prod", "confidential", "cloud_inventory", "2026-12-17", 1),
        ("res-010", "datastore", "identity-store", "identity", "prod", "highly_confidential", "cloud_inventory", "2026-12-17", 1),
        ("res-011", "application", "partner-portal", "partners", "staging", "confidential", "code_inventory", "2026-11-01", 1),
        ("res-012", "queue", "alerts-queue", "security", "prod", "internal", "cloud_inventory", "2026-12-17", 1),
        ("res-013", "application", "threat-model-ui", "security", "prod", "confidential", "code_inventory", "2026-12-16", 1),
        ("res-014", "bucket", "audit-logs", "security", "prod", "highly_confidential", "cloud_inventory", "2026-12-17", 1),
        ("res-015", "application", "dev-sandbox", "platform", "dev", "internal", "cloud_inventory", "2026-08-15", 1),
        ("res-016", "datastore", "metrics-warehouse", "data", "prod", "internal", "cloud_inventory", "2026-12-17", 1),
        ("res-017", "application", "access-reviews", "identity", "prod", "confidential", "access_inventory", "2026-12-16", 1),
        ("res-018", "application", "incident-timeline", "security", "prod", "confidential", "cloud_inventory", "2026-12-17", 1),
        # Planted governance failures -> quarantine, never silently dropped.
        ("res-019", "application", "ownerless-api", "", "prod", "confidential", "cloud_inventory", "2026-12-17", 1),
        ("res-020", "datastore", "mystery-store", "data", "prod", "secret-ish", "cloud_inventory", "2026-12-17", 1),
        ("BAD ID!", "application", "broken-record", "platform", "prod", "internal", "code_inventory", "2026-12-17", 1),
    ]
    keys = ("resource_id", "kind", "name", "owner", "environment",
            "classification", "source", "last_seen", "team_active")
    return [dict(zip(keys, r)) for r in rows]


def _quarantine_reason(rec: dict) -> str | None:
    if not rec["resource_id"].replace("-", "").isalnum() or " " in rec["resource_id"]:
        return "malformed_resource_id"
    if not rec["owner"]:
        return "missing_owner"
    if rec["classification"] not in CLASSIFICATIONS:
        return "unknown_classification"
    if rec["environment"] not in ENVIRONMENTS:
        return "unknown_environment"
    if rec["source"] not in SOURCES:
        return "unknown_source"
    return None


def build_inventory(conn: sqlite3.Connection, records: list[dict]) -> dict:
    """Normalize sightings into governed inventory + sightings + quarantine."""
    conn.executescript(
        """
        DROP TABLE IF EXISTS inventory;
        DROP TABLE IF EXISTS sightings;
        DROP TABLE IF EXISTS discovery_quarantine;
        CREATE TABLE inventory (
            resource_id TEXT PRIMARY KEY, kind TEXT, name TEXT, owner TEXT,
            environment TEXT, classification TEXT, first_seen TEXT,
            last_seen TEXT, team_active INTEGER, source_count INTEGER);
        CREATE TABLE sightings (
            resource_id TEXT, source TEXT, last_seen TEXT);
        CREATE TABLE discovery_quarantine (
            resource_id TEXT, source TEXT, reason TEXT);
        """
    )
    quarantined = 0
    for rec in records:
        reason = _quarantine_reason(rec)
        if reason:
            conn.execute(
                "INSERT INTO discovery_quarantine VALUES (?,?,?)",
                (rec["resource_id"], rec["source"], reason),
            )
            quarantined += 1
            continue
        conn.execute(
            "INSERT INTO sightings VALUES (?,?,?)",
            (rec["resource_id"], rec["source"], rec["last_seen"]),
        )
        existing = conn.execute(
            "SELECT last_seen, source_count FROM inventory WHERE resource_id=?",
            (rec["resource_id"],),
        ).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO inventory VALUES (?,?,?,?,?,?,?,?,?,1)",
                (rec["resource_id"], rec["kind"], rec["name"], rec["owner"],
                 rec["environment"], rec["classification"],
                 rec["last_seen"], rec["last_seen"], rec["team_active"]),
            )
        else:
            # Dedupe: one governed row per resource; keep the freshest
            # last_seen and count every source sighting for lineage.
            conn.execute(
                "UPDATE inventory SET last_seen=MAX(last_seen,?), "
                "first_seen=MIN(first_seen,?), source_count=source_count+1 "
                "WHERE resource_id=?",
                (rec["last_seen"], rec["last_seen"], rec["resource_id"]),
            )
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
    sightings = conn.execute("SELECT COUNT(*) FROM sightings").fetchone()[0]
    return {"inventory": total, "sightings": sightings, "quarantined": quarantined}


def governance_report(conn: sqlite3.Connection, as_of: date = AS_OF) -> dict:
    """Datasets security customers consume, computed with real SQL."""
    stale_before = (as_of - timedelta(days=STALE_DAYS)).isoformat()
    q = lambda sql, args=(): conn.execute(sql, args).fetchall()
    owner_coverage = q(
        "SELECT COUNT(*) FROM inventory WHERE owner <> ''")[0][0]
    total = q("SELECT COUNT(*) FROM inventory")[0][0]
    confidential = [r[0] for r in q(
        "SELECT resource_id FROM inventory WHERE classification IN "
        "('confidential','highly_confidential') AND environment='prod' "
        "ORDER BY resource_id")]
    stale = [r[0] for r in q(
        "SELECT resource_id FROM inventory WHERE last_seen < ? "
        "ORDER BY resource_id", (stale_before,))]
    orphaned = [r[0] for r in q(
        "SELECT resource_id FROM inventory WHERE team_active = 0 "
        "ORDER BY resource_id")]
    multi_source = [r[0] for r in q(
        "SELECT resource_id FROM inventory WHERE source_count > 1 "
        "ORDER BY resource_id")]
    by_classification = dict(q(
        "SELECT classification, COUNT(*) FROM inventory "
        "GROUP BY classification"))
    access_review = [r[0] for r in q(
        "SELECT resource_id FROM inventory WHERE environment='prod' AND "
        "classification IN ('confidential','highly_confidential') AND "
        "(team_active = 0 OR last_seen < ?) ORDER BY resource_id",
        (stale_before,))]
    return {
        "total_resources": total,
        "owner_coverage": owner_coverage,
        "confidential_prod": confidential,
        "stale_resources": stale,
        "orphaned_resources": orphaned,
        "multi_source_resources": multi_source,
        "by_classification": by_classification,
        "access_review_extract": access_review,
    }


def run_discovery(db_path=":memory:") -> dict:
    conn = sqlite3.connect(db_path)
    try:
        counts = build_inventory(conn, synthetic_discovery_records())
        return {**counts, **governance_report(conn)}
    finally:
        conn.close()


if __name__ == "__main__":
    import json

    print(json.dumps(run_discovery(), indent=2, sort_keys=True))
