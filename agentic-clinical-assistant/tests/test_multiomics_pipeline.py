"""Tests for the synthetic multi-omics ETL pipeline module."""

import pytest

from clinical_agent.multiomics_pipeline import (
    MODALITIES,
    generate_modality_rows,
    lineage_record,
    run_pipeline,
    summarize,
    validate_rows,
)


def test_each_modality_generates_full_grid():
    for modality in MODALITIES:
        rows = generate_modality_rows(modality)
        assert len(rows) == 72  # 12 samples x 6 features
        assert {r["modality"] for r in rows} == {modality}


def test_unknown_modality_rejected():
    with pytest.raises(ValueError):
        generate_modality_rows("metabolomics")


def test_generation_is_deterministic():
    assert generate_modality_rows("genomics") == generate_modality_rows("genomics")


def test_qc_quarantines_bad_and_duplicate_rows():
    good = generate_modality_rows("proteomics")[:2]
    bad = [
        {"sample_id": "SYN-001", "modality": "nope", "feature": "X", "value": 1},
        {"sample_id": "", "modality": "genomics", "feature": "TP53", "value": 1},
        {"sample_id": "SYN-002", "modality": "genomics", "feature": "TP53", "value": -1},
        dict(good[0]),
    ]
    valid, quarantined = validate_rows(good + bad)
    assert len(valid) == 2
    assert [why for _, why in quarantined] == [
        "unknown_modality", "missing_key", "bad_value", "duplicate_key"]


def test_lineage_hash_is_stable_and_counts_match():
    rows = generate_modality_rows("transcriptomics")
    first, second = lineage_record(rows, "s"), lineage_record(rows, "s")
    assert first == second
    assert first["row_count"] == 72 and first["samples"] == 12
    assert len(first["sha256"]) == 64


def test_summary_covers_every_feature():
    valid, _ = validate_rows(
        [r for m in MODALITIES for r in generate_modality_rows(m)])
    summary = summarize(valid)
    assert len(summary) == 18  # 3 modalities x 6 features
    assert all(s["n"] == 12 and s["mean"] > 0 for s in summary)


def test_run_pipeline_end_to_end():
    result = run_pipeline(extra_rows=[
        {"sample_id": "SYN-001", "modality": "genomics",
         "feature": "BRCA1", "value": -5}])
    assert result["ingested"] == 217
    assert result["valid"] == 216
    assert result["quarantined"][0]["reason"] == "bad_value"
    assert result["lineage"]["modalities"] == sorted(MODALITIES)
