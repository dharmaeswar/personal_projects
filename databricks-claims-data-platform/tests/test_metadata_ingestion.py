import pytest
from claims_platform.metadata_ingestion import (
    DatasetSpec, check_schema_evolution, incremental_filter,
    quality_gate, merge_upsert, run_ingestion)

SPEC = DatasetSpec(
    name="member_claims", primary_key="claim_id",
    schema={"claim_id": "string", "member_id": "string",
            "paid_amount": "double", "service_date": "date",
            "updated_at": "timestamp"},
    partition_by="service_date", not_null=("member_id",),
    tags={"domain": "claims", "pii": "yes", "owner": "data-platform"})

ROWS = [
    {"claim_id": "C1", "member_id": "M1", "paid_amount": 100.0,
     "service_date": "2026-12-01", "updated_at": "2026-12-02"},
    {"claim_id": "C2", "member_id": "", "paid_amount": 50.0,
     "service_date": "2026-12-01", "updated_at": "2026-12-03"},
    {"claim_id": "C3", "member_id": "M3", "paid_amount": 75.0,
     "service_date": "2026-12-02", "updated_at": "2026-12-01"},
]

def test_spec_validation():
    assert SPEC.validate()
    with pytest.raises(ValueError):
        DatasetSpec("x", "nope", {"a": "string"}, "a").validate()

def test_schema_evolution_additive_ok_dropped_rejected():
    assert check_schema_evolution(SPEC, list(SPEC.schema) + ["new_col"])["added"] == ["new_col"]
    with pytest.raises(ValueError):
        check_schema_evolution(SPEC, ["claim_id"])

def test_incremental_filter():
    assert [r["claim_id"] for r in incremental_filter(ROWS, SPEC, "2026-12-01")] == ["C1", "C2"]

def test_quality_gate_quarantines_null_member():
    good, bad = quality_gate(ROWS, SPEC)
    assert [r["claim_id"] for r in good] == ["C1", "C3"]
    assert bad[0]["_reasons"] == ["null_member_id"]

def test_merge_upsert_counts():
    merged, stats = merge_upsert([ROWS[0]], [{**ROWS[0], "paid_amount": 111.0}, ROWS[2]], SPEC)
    assert stats == {"inserted": 1, "updated": 1}
    assert {r["claim_id"]: r["paid_amount"] for r in merged}["C1"] == 111.0

def test_run_ingestion_end_to_end():
    merged, quarantine, report = run_ingestion(SPEC, [], ROWS, watermark="2026-11-30")
    assert len(merged) == 2 and len(quarantine) == 1
    assert report["watermark"] == "2026-12-03"
    assert report["lineage"]["tags"]["pii"] == "yes"
    assert report["lineage"]["partitions"] == ["2026-12-01", "2026-12-02"]
