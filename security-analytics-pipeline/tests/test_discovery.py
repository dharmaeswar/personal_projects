"""Discovery inventory tests: dedupe, quarantine, governance datasets."""

import sqlite3

from security_analytics.discovery import (
    build_inventory,
    governance_report,
    run_discovery,
    synthetic_discovery_records,
)


def _built():
    conn = sqlite3.connect(":memory:")
    counts = build_inventory(conn, synthetic_discovery_records())
    return conn, counts


def test_counts_dedupe_and_quarantine():
    conn, counts = _built()
    assert counts == {"inventory": 18, "sightings": 21, "quarantined": 3}
    reasons = dict(conn.execute(
        "SELECT resource_id, reason FROM discovery_quarantine").fetchall())
    assert reasons == {
        "res-019": "missing_owner",
        "res-020": "unknown_classification",
        "BAD ID!": "malformed_resource_id",
    }
    # Quarantined resources never enter the governed inventory.
    ids = {r[0] for r in conn.execute("SELECT resource_id FROM inventory")}
    assert "res-019" not in ids and "res-020" not in ids


def test_duplicate_sightings_collapse_to_one_row():
    conn, _ = _built()
    row = conn.execute(
        "SELECT source_count, first_seen, last_seen FROM inventory "
        "WHERE resource_id='res-001'").fetchone()
    assert row == (2, "2026-12-16", "2026-12-17")
    report = governance_report(conn)
    assert report["multi_source_resources"] == ["res-001", "res-003", "res-009"]


def test_governance_datasets():
    report = run_discovery()
    assert report["total_resources"] == 18
    assert report["owner_coverage"] == 18
    assert report["stale_resources"] == ["res-005", "res-006", "res-011", "res-015"]
    assert report["orphaned_resources"] == ["res-005", "res-006"]
    assert report["access_review_extract"] == ["res-005", "res-006"]
    assert len(report["confidential_prod"]) == 10
    assert report["by_classification"]["highly_confidential"] == 4


def test_unknown_environment_and_source_quarantined():
    rec = dict(synthetic_discovery_records()[0])
    rec.update(resource_id="res-099", environment="moon")
    conn = sqlite3.connect(":memory:")
    counts = build_inventory(conn, [rec])
    assert counts["quarantined"] == 1 and counts["inventory"] == 0
    rec.update(environment="prod", source="carrier_pigeon")
    counts = build_inventory(conn, [rec])
    assert counts["quarantined"] == 1
    reason = conn.execute(
        "SELECT reason FROM discovery_quarantine").fetchone()[0]
    assert reason == "unknown_source"
