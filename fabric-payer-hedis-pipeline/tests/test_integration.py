"""Tests for the integration framework and migration validation."""

import pytest

from fabric_hedis.integration import (
    SourceRegistry, apply_transforms, azure_sql_staging_ddl,
    validate_migration)


def test_source_registry_rejects_unknown_kind_and_duplicates():
    reg = SourceRegistry()
    reg.register("payer-sftp", "sftp", {"host": "sftp.example"})
    reg.register("claims-sql", "azure_sql", {"server": "sql.example"})
    assert reg.get("payer-sftp")["kind"] == "sftp"
    assert reg.sources_of_kind("azure_sql") == ["claims-sql"]
    with pytest.raises(ValueError):
        reg.register("bad", "kafka", {})
    with pytest.raises(ValueError):
        reg.register("payer-sftp", "sftp", {})


def test_transforms_rename_cast_default_drop():
    row = {"member": "M001", "amount": "250", "status": None}
    rules = [("member", "rename", "member_id"),
             ("amount", "cast", "int"),
             ("status", "default", "pending"),
             ("junk", "drop", None)]
    out = apply_transforms(row, rules)
    assert out == {"member_id": "M001", "amount": 250, "status": "pending"}
    with pytest.raises(ValueError):
        apply_transforms(row, [("amount", "explode", None)])


def test_migration_validation_passes_on_match():
    source = [{"id": 1, "amount": 100}, {"id": 2, "amount": 200}]
    target = [{"id": 2, "amount": 200}, {"id": 1, "amount": 100}]
    ok, report = validate_migration(source, target, ["id", "amount"])
    assert ok
    assert report["source_rows"] == report["target_rows"] == 2
    assert report["checksums_match"]


def test_migration_validation_catches_missing_row():
    source = [{"id": 1}, {"id": 2}]
    ok, report = validate_migration(source, [{"id": 1}], ["id"])
    assert not ok
    assert "row count mismatch" in report["problem"]


def test_migration_validation_catches_changed_value():
    source = [{"id": 1, "amount": 100}]
    target = [{"id": 1, "amount": 101}]
    ok, report = validate_migration(source, target, ["id", "amount"])
    assert not ok
    assert "checksum mismatch" in report["problem"]


def test_azure_sql_staging_ddl_structure():
    ddl = azure_sql_staging_ddl(
        "stg_claims",
        [("claim_id", "NVARCHAR(50)"), ("paid_amount", "DECIMAL(18,2)")])
    assert ddl.startswith("CREATE TABLE dbo.stg_claims (")
    assert "[claim_id] NVARCHAR(50) NOT NULL" in ddl
    assert "[paid_amount] DECIMAL(18,2) NOT NULL" in ddl
    assert "[load_id] UNIQUEIDENTIFIER NOT NULL" in ddl
    assert "SYSUTCDATETIME()" in ddl
    assert ddl.rstrip().endswith(");")
