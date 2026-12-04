"""Tests for the Supply Chain Master Data Health Monitor.

The seed plants 17 defects across 18 rules, so the expected counts below
are exact: 17 violations, 1 rule passing (DQ-09, every BOM parent exists),
overall health 5.6%.
"""

import csv
import sqlite3

import pytest

from master_data import (
    build_dashboard_text,
    build_db,
    build_exceptions,
    build_kpi_rows,
    build_root_cause_text,
    classify_violations,
    domain_health,
    integration_failure_rate,
    integration_root_causes,
    kpi_summary,
    lifecycle_mix,
    quality_score,
    run_all_rules,
    run_rule,
    top_cause,
)
from master_data.quality import RULES


@pytest.fixture()
def conn():
    c = build_db()
    yield c
    c.close()


def test_seed_row_counts(conn):
    counts = {
        t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("items", "products", "bom", "sourcing", "logistics", "integration_log")
    }
    assert counts == {
        "items": 15,
        "products": 6,
        "bom": 8,
        "sourcing": 7,
        "logistics": 6,
        "integration_log": 6,
    }


def test_rule_count_and_ids():
    assert len(RULES) == 18
    assert [r["id"] for r in RULES] == [f"DQ-{i:02d}" for i in range(1, 19)]
    assert {r["domain"] for r in RULES} == {"item", "product", "bom", "sourcing", "logistics"}


def test_all_rules_are_valid_sql(conn):
    for rule in RULES:
        rows = conn.execute(rule["sql"]).fetchall()
        assert isinstance(rows, list)


def test_missing_description_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-01"))
    assert offenders == ["ITM-1009"]


def test_missing_uom_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-02"))
    assert offenders == ["ITM-1010"]


def test_unknown_plant_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-03"))
    assert offenders == ["ITM-1013"]


def test_draft_item_flagged_as_unreleased(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-04"))
    assert offenders == ["ITM-1014"]


def test_orphan_product_item_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-06"))
    assert offenders == ["PRD-B200"]


def test_bom_parent_rule_passes(conn):
    # Every BOM parent exists in items, so DQ-09 is the one passing rule.
    rule = next(r for r in RULES if r["id"] == "DQ-09")
    assert run_rule(conn, rule) == []


def test_bom_component_missing_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-08"))
    assert offenders == ["BOM-02/ITM-9998"]


def test_zero_bom_quantity_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-10"))
    assert offenders == ["BOM-04/ITM-1005"]


def test_sourcing_without_supplier_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-11"))
    assert offenders == ["SRC-04"]


def test_negative_lead_time_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-13"))
    assert offenders == ["SRC-05"]


def test_unknown_logistics_plant_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-14"))
    assert offenders == ["LAN-03"]


def test_orphan_logistics_item_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-15"))
    assert offenders == ["LAN-04"]


def test_stale_item_sync_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-17"))
    assert offenders == ["ITM-1012"]


def test_stale_bom_sync_caught(conn):
    offenders = run_rule(conn, next(r for r in RULES if r["id"] == "DQ-18"))
    assert offenders == ["BOM-04"]


def test_run_all_rules_totals(conn):
    results = run_all_rules(conn)
    assert len(results) == 18
    assert sum(r["violation_count"] for r in results) == 17
    assert sum(1 for r in results if r["passed"]) == 1
    assert quality_score(results) == 5.6


def test_clean_db_passes_everything():
    clean = sqlite3.connect(":memory:")
    clean.executescript(
        "CREATE TABLE items (item_id TEXT PRIMARY KEY, description TEXT, uom TEXT, "
        "status TEXT, plant TEXT, source_system TEXT, last_sync TEXT);"
        "CREATE TABLE products (product_id TEXT PRIMARY KEY, item_id TEXT, family TEXT, "
        "description TEXT, status TEXT, source_system TEXT, last_sync TEXT);"
        "CREATE TABLE bom (bom_id TEXT, parent_item_id TEXT, component_item_id TEXT, "
        "quantity REAL, status TEXT, source_system TEXT, last_sync TEXT, "
        "PRIMARY KEY (bom_id, component_item_id));"
        "CREATE TABLE sourcing (sourcing_id TEXT PRIMARY KEY, item_id TEXT, "
        "supplier_id TEXT, supplier_name TEXT, plant TEXT, lead_time_days INTEGER, "
        "status TEXT, source_system TEXT, last_sync TEXT);"
        "CREATE TABLE logistics (lane_id TEXT PRIMARY KEY, origin_plant TEXT, "
        "destination_plant TEXT, item_id TEXT, mode TEXT, transit_days INTEGER, "
        "status TEXT, source_system TEXT, last_sync TEXT);"
    )
    clean.execute(
        "INSERT INTO items VALUES ('ITM-1', 'Widget', 'EA', 'ACTIVE', 'PLT-SC1', 'SAP', '2026-12-03')"
    )
    clean.execute(
        "INSERT INTO products VALUES ('PRD-1', 'ITM-1', 'Fam', 'Widget product', 'ACTIVE', 'SAP', '2026-12-03')"
    )
    clean.execute(
        "INSERT INTO bom VALUES ('BOM-1', 'ITM-1', 'ITM-1', 1, 'ACTIVE', 'SAP', '2026-12-03')"
    )
    clean.execute(
        "INSERT INTO sourcing VALUES ('SRC-1', 'ITM-1', 'SUP-1', 'Supplier', 'PLT-SC1', 5, 'ACTIVE', 'SAP', '2026-12-03')"
    )
    clean.execute(
        "INSERT INTO logistics VALUES ('LAN-1', 'PLT-SC1', 'PLT-SC2', 'ITM-1', 'TRUCK', 2, 'ACTIVE', 'SAP', '2026-12-03')"
    )
    results = run_all_rules(clean)
    assert all(r["passed"] for r in results)
    assert quality_score(results) == 100.0
    clean.close()


def test_domain_health(conn):
    health = {d["domain"]: d for d in domain_health(conn)}
    assert health["item"] == {
        "domain": "item",
        "rules_run": 5,
        "rules_passed": 0,
        "violations": 5,
        "health_pct": 0.0,
    }
    assert health["bom"]["health_pct"] == 25.0
    assert health["bom"]["rules_passed"] == 1
    assert health["product"]["violations"] == 3
    assert health["sourcing"]["violations"] == 3
    assert health["logistics"]["violations"] == 3


def test_lifecycle_mix(conn):
    mix = lifecycle_mix(conn)
    assert mix["item"] == {"ACTIVE": 12, "DRAFT": 1, "OBSOLETE": 1, "PHASED_OUT": 1}
    assert mix["product"]["DRAFT"] == 1
    assert mix["bom"]["OBSOLETE"] == 1


def test_integration_failure_rate(conn):
    rates = {r["domain"]: r for r in integration_failure_rate(conn)}
    assert rates["item"]["sent"] == 2980
    assert rates["item"]["failed"] == 12
    assert rates["item"]["failure_rate_pct"] == 0.4
    assert rates["sourcing"]["failure_rate_pct"] == 0.77


def test_kpi_summary(conn):
    summary = kpi_summary(conn)
    assert summary["overall_health_pct"] == 5.6
    assert summary["rules_run"] == 18
    assert summary["rules_passed"] == 1
    assert summary["rules_failed"] == 17
    assert summary["total_master_data_rows"] == 42
    assert summary["total_violations"] == 17


def test_root_cause_grouping(conn):
    results = run_all_rules(conn)
    causes = {c["cause"]: c for c in classify_violations(results)}
    assert causes["invalid_value"]["violations"] == 5
    assert causes["missing_value"]["violations"] == 4
    assert causes["missing_reference"]["violations"] == 4
    assert causes["stale_sync"]["violations"] == 2
    assert causes["unreleased_state"]["violations"] == 2
    assert "ITM-1009" in causes["missing_value"]["examples"]
    assert top_cause(results)["cause"] == "invalid_value"


def test_integration_root_causes(conn):
    causes = integration_root_causes(conn)
    assert causes[0]["failure_reason"] == "stale snapshot load"
    assert causes[0]["records_failed"] == 12
    assert sum(c["records_failed"] for c in causes) == 19


def test_exceptions_have_fixes(conn):
    exceptions = build_exceptions(conn)
    assert len(exceptions) == 17
    assert all(e["recommended_fix"] for e in exceptions)
    assert all(e["rule_id"].startswith("DQ-") for e in exceptions)
    orphan = next(e for e in exceptions if e["record_key"] == "PRD-B200")
    assert "item" in orphan["recommended_fix"].lower()


def test_kpi_rows(conn):
    rows = build_kpi_rows(conn)
    assert len(rows) == 6  # overall + 5 domains
    overall = rows[0]
    assert overall["domain"] == "overall"
    assert overall["health_pct"] == 5.6
    assert overall["violations"] == 17


def test_dashboard_text(conn):
    text = build_dashboard_text(conn)
    assert "Overall health: 5.6%" in text
    assert "Master data rows checked: 42" in text
    assert "Total violations: 17" in text
    assert "bom" in text and "25.0%" in text


def test_root_cause_text(conn):
    text = build_root_cause_text(conn)
    assert "invalid_value" in text
    assert "stale snapshot load" in text
    assert "12 records failed" in text


def test_csv_writers_round_trip(conn, tmp_path):
    kpi_path = tmp_path / "kpis.csv"
    exc_path = tmp_path / "exceptions.csv"
    from master_data import write_exception_csv, write_kpi_csv

    assert write_kpi_csv(conn, kpi_path) == 6
    assert write_exception_csv(conn, exc_path) == 17
    with open(kpi_path) as f:
        kpi_rows = list(csv.DictReader(f))
    assert kpi_rows[0]["domain"] == "overall"
    with open(exc_path) as f:
        exc_rows = list(csv.DictReader(f))
    assert len(exc_rows) == 17
    assert exc_rows[0]["rule_id"].startswith("DQ-")
