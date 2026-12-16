"""Tests for multi-source migration + DQ audit (Dec 16, 2026 update)."""

import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from spark_pipeline.source_migration import (  # noqa: E402
    SOURCES, Column, SchemaModel, audit_migration, cast_value,
    demo_extract, demo_models, elt_batch_load, replicate_since, run_demo,
)


def test_all_five_source_systems_mapped():
    assert set(SOURCES) == {"sqlserver", "postgresql", "redshift", "db2", "mysql"}


def test_cast_value_types_and_failures():
    assert cast_value("42", "int") == 42
    assert cast_value("12.30", "decimal") == Decimal("12.30")
    assert cast_value("1", "bool") is True
    assert cast_value("", "decimal") is None
    for raw, caster in [("x", "int"), ("x", "decimal"), ("maybe", "bool")]:
        try:
            cast_value(raw, caster)
            raise AssertionError("expected ValueError")
        except ValueError:
            pass


def test_ddl_renders_target_types_and_pk():
    ddl = demo_models()["db2"].render_ddl()
    assert "CREATE TABLE curated.policy_account" in ddl
    assert "account_id bigint PRIMARY KEY" in ddl
    assert "balance decimal(18,2)" in ddl


def test_unmapped_type_rejected():
    model = SchemaModel("t", "mysql", [Column("c", "geometry")])
    try:
        model.target_columns()
        raise AssertionError("expected ValueError")
    except ValueError:
        pass


def test_elt_load_quarantines_bad_row_whole():
    model = demo_models()["sqlserver"]
    result = elt_batch_load(model, demo_extract("sqlserver"))
    assert len(result["loaded"]) == 5
    assert len(result["quarantine"]) == 1
    assert result["quarantine"][0]["failures"][0]["column"] == "balance"
    assert all(isinstance(r["account_id"], int) for r in result["loaded"])


def test_audit_root_causes_and_reconciliation():
    model = demo_models()["postgresql"]
    raw = demo_extract("postgresql")
    audit = audit_migration(model, raw, elt_batch_load(model, raw),
                            amount_col="balance")
    assert audit["source_rows"] == 6
    assert audit["quarantined_rows"] == 1
    assert audit["duplicate_primary_keys"] == 1
    assert audit["root_causes"]["cast_failure:balance"] == 1
    assert audit["root_causes"]["duplicate_primary_key"] == 1
    assert audit["status"] == "FAIL"
    rec = audit["reconciliation"]
    assert rec["balanced"] is True
    assert Decimal(rec["source_total"]) == Decimal("291.00")
    assert Decimal(rec["target_total"]) == Decimal("291.00")


def test_clean_load_passes_audit():
    model = demo_models()["mysql"]
    raw = demo_extract("mysql")[:2]
    audit = audit_migration(model, raw, elt_batch_load(model, raw),
                            amount_col="balance")
    assert audit["status"] == "PASS"
    assert audit["root_causes"] == {}


def test_watermark_replication():
    rows = demo_extract("redshift")
    changed, mark = replicate_since(rows, "2026-12-15T23:59:59")
    assert len(changed) == 3
    assert mark == "2026-12-16T09:00:00"
    again, mark2 = replicate_since(rows, mark)
    assert again == [] and mark2 == mark


def test_demo_covers_every_source():
    report = run_demo()
    assert set(report) == set(SOURCES)
    for entry in report.values():
        assert entry["audit"]["loaded_rows"] == 5
