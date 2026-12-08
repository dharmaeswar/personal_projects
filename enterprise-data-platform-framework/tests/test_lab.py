"""Tests for the laboratory data platform module (IQVIA R1559809).

Covers the seeded sources, the canonical model, the quarantine gate,
both mart builds (ETL in Python, ELT in SQL), the Python-vs-SQL
reconciliation, the lineage manifest, and the append-only audit log.
"""
import json
import os
import sqlite3

import pytest

from data_platform.lab import (
    TEST_CATALOG,
    AuditLog,
    build_lineage,
    build_marts_elt,
    build_marts_etl,
    generate_labmatrix_rows,
    generate_ltms_rows,
    generate_specimens,
    ingest,
    is_out_of_range,
    mart_summary,
    provision_demo_environment,
    reconcile_python_sql,
    to_canonical,
)


@pytest.fixture
def specimens():
    return generate_specimens()


@pytest.fixture
def sources(specimens):
    return (generate_ltms_rows(specimens), generate_labmatrix_rows(specimens))


def test_seeded_sources_are_deterministic(specimens):
    assert generate_ltms_rows(specimens) == generate_ltms_rows(specimens)
    assert generate_labmatrix_rows(specimens) == generate_labmatrix_rows(specimens)
    assert generate_specimens() == generate_specimens()


def test_source_row_counts(specimens):
    assert len(generate_ltms_rows(specimens)) == 40
    assert len(generate_labmatrix_rows(specimens)) == 36
    assert len(specimens) == 24


def test_ltms_adapter_maps_to_canonical(specimens):
    row = generate_ltms_rows(specimens)[0]
    result = to_canonical(row, "LTMS")
    assert result.source_system == "LTMS"
    assert result.specimen_id == "SPC-1000"
    assert result.test_code in TEST_CATALOG
    assert result.value >= 0


def test_labmatrix_adapter_maps_to_canonical(specimens):
    row = generate_labmatrix_rows(specimens)[0]
    result = to_canonical(row, "LabMatrix")
    assert result.source_system == "LabMatrix"
    assert result.specimen_id.startswith("SPC-")
    assert result.test_code in TEST_CATALOG


def test_negative_value_quarantined(sources):
    ltms_rows, _ = sources
    _, bad = ingest(ltms_rows, "LTMS")
    reasons = [entry["reason"] for entry in bad]
    assert any("negative result value" in r for r in reasons)
    assert len(bad) == 2  # negative value + missing specimen id


def test_missing_specimen_id_quarantined(sources):
    ltms_rows, _ = sources
    _, bad = ingest(ltms_rows, "LTMS")
    assert any("missing specimen id" in e["reason"] for e in bad)


def test_duplicate_result_id_quarantined(sources):
    _, lm_rows = sources
    _, bad = ingest(lm_rows, "LabMatrix")
    assert any("duplicate result id" in e["reason"] for e in bad)
    assert len(bad) == 2  # duplicate id + unknown test code


def test_unknown_test_code_quarantined(sources):
    _, lm_rows = sources
    _, bad = ingest(lm_rows, "LabMatrix")
    assert any("unknown test code ZZZ9" in e["reason"] for e in bad)


def test_ingest_valid_counts(sources):
    ltms_rows, lm_rows = sources
    ltms_valid, _ = ingest(ltms_rows, "LTMS")
    lm_valid, _ = ingest(lm_rows, "LabMatrix")
    assert len(ltms_valid) == 38
    assert len(lm_valid) == 34


def test_etl_marts_row_counts(specimens, sources):
    ltms_rows, lm_rows = sources
    valid, _ = ingest(ltms_rows, "LTMS")
    more, _ = ingest(lm_rows, "LabMatrix")
    conn = sqlite3.connect(":memory:")
    counts = build_marts_etl(valid + more, specimens, conn)
    assert counts == {"dim_specimen": 24, "fact_lab_result": 72}
    assert conn.execute("SELECT COUNT(*) FROM fact_lab_result").fetchone()[0] == 72
    conn.close()


def test_elt_marts_equal_etl_marts(specimens, sources):
    ltms_rows, lm_rows = sources
    valid, _ = ingest(ltms_rows, "LTMS")
    more, _ = ingest(lm_rows, "LabMatrix")
    conn = sqlite3.connect(":memory:")
    build_marts_etl(valid + more, specimens, conn, prefix="")
    elt = build_marts_elt([(r, "LTMS") for r in ltms_rows]
                          + [(r, "LabMatrix") for r in lm_rows],
                          specimens, conn, prefix="elt_")
    assert elt["fact_lab_result"] == 72
    assert mart_summary(conn, "") == mart_summary(conn, "elt_")
    conn.close()


def test_reconciliation_zero_mismatches(specimens, sources):
    ltms_rows, lm_rows = sources
    valid, _ = ingest(ltms_rows, "LTMS")
    more, _ = ingest(lm_rows, "LabMatrix")
    conn = sqlite3.connect(":memory:")
    build_marts_etl(valid + more, specimens, conn)
    assert reconcile_python_sql(valid + more, conn) == []
    conn.close()


def test_mart_summary_math_on_hand_built_rows():
    from data_platform.lab import LabResult
    rows = [
        LabResult("R1", "SPC-1000", "GLUC", 80.0, "mg/dL", "2026-10-05", "LTMS"),
        LabResult("R2", "SPC-1001", "GLUC", 100.0, "mg/dL", "2026-10-05", "LTMS"),
        LabResult("R3", "SPC-1002", "GLUC", 90.0, "mg/dL", "2026-10-06", "LTMS"),
    ]
    assert is_out_of_range(rows[1]) is True   # 100 > 99 ref high
    assert is_out_of_range(rows[0]) is False
    specimens = generate_specimens()
    conn = sqlite3.connect(":memory:")
    build_marts_etl(rows, specimens, conn)
    summary = mart_summary(conn)
    assert len(summary) == 1
    assert summary[0] == {"test_code": "GLUC", "n": 3, "mean": 90.0,
                          "min": 80.0, "max": 100.0, "out_of_range": 1}
    conn.close()


def test_lineage_manifest_lists_sources_steps_targets():
    lineage = build_lineage(
        "abc123",
        sources=[{"system": "LTMS", "rows": 40}],
        steps=["ingest", "build marts"],
        targets=["dim_specimen", "fact_lab_result"],
        counts={"valid_results": 72})
    assert lineage["run_id"] == "abc123"
    assert lineage["sources"][0]["system"] == "LTMS"
    assert "fact_lab_result" in lineage["targets"]
    assert lineage["counts"]["valid_results"] == 72


def test_audit_log_is_append_only(tmp_path):
    path = str(tmp_path / "audit.jsonl")
    log = AuditLog(path)
    log.append("demo", "seed", "first run")
    first = open(path, encoding="utf-8").read()
    log.append("demo", "ingest", "second entry")
    lines = open(path, encoding="utf-8").read().splitlines()
    assert len(lines) == 2
    assert lines[0] == first.strip()
    entries = log.entries()
    assert entries[0]["action"] == "seed"
    assert entries[1]["action"] == "ingest"


def test_demo_environment_end_to_end(tmp_path):
    summary = provision_demo_environment(
        db_path=str(tmp_path / "lab.db"),
        output_dir=str(tmp_path / "out"))
    assert summary["specimens"] == 24
    assert summary["valid_results"] == 72
    assert summary["quarantined"] == 4
    assert summary["fact_rows"] == 72
    assert summary["reconciliation_mismatches"] == 0
    assert summary["etl_equals_elt"] is True
    assert len(summary["mart_summary"]) == 8  # one row per test code
    assert os.path.exists(tmp_path / "out" / "lineage.json")
    assert os.path.exists(tmp_path / "out" / "summary.txt")
    assert os.path.exists(tmp_path / "out" / "mart_summary.csv")
    lineage = json.load(open(tmp_path / "out" / "lineage.json"))
    assert lineage["counts"]["quarantined"] == 4
    assert {s["system"] for s in lineage["sources"]} == {"LTMS", "LabMatrix"}
