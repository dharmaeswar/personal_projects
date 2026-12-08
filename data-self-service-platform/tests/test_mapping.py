"""Tests for the LLM-assisted field mapping (scorer, guardrails, evaluation)."""

from selfservice.mapping import (
    STANDARD_MODEL,
    apply_guardrails,
    evaluate_mappings,
    generate_validation_pattern,
    suggest_mappings,
)
from selfservice.models import FieldType, SourceField


def _sources() -> list[SourceField]:
    return [
        SourceField(name="cust_id", inferred_type=FieldType.STRING, sample_values=["C001"]),
        SourceField(name="full_name", inferred_type=FieldType.STRING, sample_values=["Ada Lovelace"]),
        SourceField(name="dob", inferred_type=FieldType.DATE, sample_values=["1990-05-01"]),
        SourceField(name="email_address", inferred_type=FieldType.STRING, sample_values=["a@b.com"]),
        SourceField(name="zip", inferred_type=FieldType.STRING, sample_values=["14201"]),
        SourceField(name="mystery_col", inferred_type=FieldType.STRING, sample_values=["x"]),
    ]


def test_exact_and_synonym_matches_score_high():
    suggestions = {s.source_field: s for s in suggest_mappings(_sources(), STANDARD_MODEL)}
    assert suggestions["cust_id"].target_field == "client_id"
    assert suggestions["cust_id"].confidence >= 0.80
    assert suggestions["full_name"].target_field == "client_name"
    assert suggestions["dob"].target_field == "date_of_birth"
    assert suggestions["email_address"].target_field == "email"
    assert suggestions["zip"].target_field == "postal_code"


def test_unmatched_field_is_flagged_not_mapped():
    suggestions = {s.source_field: s for s in suggest_mappings(_sources(), STANDARD_MODEL)}
    mystery = suggestions["mystery_col"]
    assert mystery.target_field is None
    assert mystery.needs_review is True


def test_pii_targets_never_auto_apply():
    suggestions = apply_guardrails(suggest_mappings(_sources(), STANDARD_MODEL), STANDARD_MODEL)
    by_source = {s.source_field: s for s in suggestions}
    # email and dob are PII targets: high confidence but still need review.
    assert by_source["email_address"].auto_applied is False
    assert by_source["email_address"].needs_review is True
    assert by_source["dob"].auto_applied is False
    # non-PII high-confidence mapping auto-applies.
    assert by_source["cust_id"].auto_applied is True
    assert by_source["cust_id"].needs_review is False


def test_low_confidence_needs_review():
    suggestions = apply_guardrails(suggest_mappings(_sources(), STANDARD_MODEL), STANDARD_MODEL)
    by_source = {s.source_field: s for s in suggestions}
    assert by_source["mystery_col"].auto_applied is False


def test_evaluation_against_expert_decisions():
    expert = {
        "cust_id": "client_id",
        "full_name": "client_name",
        "dob": "date_of_birth",
        "email_address": "email",
        "zip": "postal_code",
    }
    suggestions = suggest_mappings(_sources(), STANDARD_MODEL)
    scores = evaluate_mappings(suggestions, expert)
    assert scores["precision"] == 1.0
    assert scores["recall"] == 1.0
    assert scores["correct"] == 5


def test_evaluation_penalizes_wrong_mapping():
    expert = {"cust_id": "client_name"}  # deliberately wrong expert label
    suggestions = suggest_mappings(_sources(), STANDARD_MODEL)
    scores = evaluate_mappings(suggestions, expert)
    assert scores["precision"] < 1.0


def test_generated_validation_patterns():
    email = next(t for t in STANDARD_MODEL if t.name == "email")
    assert generate_validation_pattern(email) == r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    zipf = next(t for t in STANDARD_MODEL if t.name == "postal_code")
    assert generate_validation_pattern(zipf) == r"^\d{5}(-\d{4})?$"
    premium = next(t for t in STANDARD_MODEL if t.name == "premium_amount")
    assert generate_validation_pattern(premium) == r"^-?\d+(\.\d+)?$"
