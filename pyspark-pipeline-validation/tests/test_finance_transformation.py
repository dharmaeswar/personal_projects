"""Tests for spark_pipeline.finance_transformation (synthetic data only)."""
from spark_pipeline.finance_transformation import (
    CANONICAL_FIELDS, RESTRICTED_FIELDS, gold_aggregates, run_pipeline,
    to_canonical, trusted_ai_dataset, validate,
)


def test_pipeline_counts():
    r = run_pipeline()
    assert r["raw"] == 9
    assert len(r["clean"]) == 4
    assert len(r["quarantine"]) == 5


def test_quarantine_reasons():
    r = run_pipeline()
    reasons = {row["entry_id"]: reason for row, reason in r["quarantine"]}
    assert reasons["JE-3"] == "unknown_entity"
    assert reasons["JE-4"] == "invalid_period"
    assert reasons["JE-6"] == "missing_required"
    assert reasons["JE-8"] == "unsupported_currency"
    assert "duplicate_entry_id" in reasons.values()


def test_restricted_fields_never_published():
    r = run_pipeline()
    for row in r["clean"] + r["gold"] + r["ai_dataset"]:
        assert not (RESTRICTED_FIELDS & set(row))


def test_canonical_mapping_api_and_flat_file():
    api = to_canonical("api", {"id": "X1", "entityCode": "ENT-100", "glAccount": "6100",
                               "period": "2026-11", "amt": 5.0, "ccy": "USD"})
    assert tuple(api) == CANONICAL_FIELDS and api["amount"] == 5.0
    flat = to_canonical("flat_file", {"entry_id": "X2", "entity": "ENT-100", "account": "6100",
                                      "period": "2026-11", "amount": "7.50", "currency": "USD",
                                      "tax_id": "12-3456789"})
    assert flat["amount"] == 7.50 and "tax_id" not in flat


def test_gold_reconciles_to_clean():
    r = run_pipeline()
    assert r["reconciled"] is True
    assert abs(sum(g["total_amount"] for g in r["gold"])
               - sum(c["amount"] for c in r["clean"])) < 0.01


def test_gold_grouping():
    clean, _ = validate([
        {"entry_id": "A", "entity": "ENT-100", "account": "6100", "period": "2026-11", "amount": 100.0, "currency": "USD", "source": "api"},
        {"entry_id": "B", "entity": "ENT-100", "account": "6100", "period": "2026-11", "amount": 50.0, "currency": "USD", "source": "database"},
    ])
    gold = gold_aggregates(clean)
    assert len(gold) == 1 and gold[0]["total_amount"] == 150.0


def test_lineage_covers_every_clean_row():
    r = run_pipeline()
    assert {e["entry_id"] for e in r["lineage"]} == {c["entry_id"] for c in r["clean"]}
    assert {e["source"] for e in r["lineage"]} <= {"flat_file", "api", "database"}


def test_ai_dataset_hashes_entity():
    rows = trusted_ai_dataset([{"entry_id": "A", "entity": "ENT-100", "account": "6100",
                                "period": "2026-11", "amount": 1.0, "currency": "USD", "source": "api"}])
    assert "entity" not in rows[0] and len(rows[0]["entity_hash"]) == 12


def test_validate_rejects_bad_amount_string():
    row = to_canonical("flat_file", {"entry_id": "X", "entity": "ENT-100", "account": "6100",
                                     "period": "2026-11", "amount": "n/a", "currency": "USD"})
    clean, quarantine = validate([row])
    assert clean == [] and quarantine[0][1] == "missing_required"
