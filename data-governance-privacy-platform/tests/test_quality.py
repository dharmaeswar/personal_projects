"""Tests for the data-quality framework (governance/quality.py)."""

from datetime import datetime, timedelta

import pytest

from governance.quality import (
    QualityRule,
    evaluate_rule,
    open_remediations,
    score_dataset,
)

NOW = datetime(2026, 12, 8, 9, 0, 0)

ROWS = [
    {"id": "A", "email": "ana@example.com", "age": 34,
     "ts": NOW - timedelta(hours=2), "status": "active", "plan": "standard"},
    {"id": "B", "email": "not-an-email", "age": 41,
     "ts": NOW - timedelta(hours=30), "status": "active", "plan": "premium"},
    {"id": "C", "email": None, "age": 29,
     "ts": NOW - timedelta(hours=1), "status": "cancelled", "plan": "legacy"},
]


def _rule(rule_id, column, dimension, kind, **kw):
    return QualityRule(rule_id, "ds", column, dimension, kind, **kw)


def test_not_null_catches_missing_email():
    result = evaluate_rule(_rule("R1", "email", "completeness", "not_null"), ROWS)
    assert result.checked == 3 and result.passed == 2
    assert abs(result.pass_rate - 2 / 3) < 1e-9
    assert result.failures[0]["value"] is None


def test_regex_validity_catches_bad_and_missing_email():
    rule = _rule("R2", "email", "validity", "matches_regex",
                 params={"pattern": r"^[^@\s]+@[^@\s]+\.[^@\s]+$"})
    result = evaluate_rule(rule, ROWS)
    assert result.passed == 1  # only ana@example.com matches


def test_in_range_accuracy_flags_out_of_range_age():
    rule = _rule("R3", "age", "accuracy", "in_range", params={"low": 0, "high": 120})
    result = evaluate_rule(rule, [{**ROWS[0], "age": 250}, ROWS[1], ROWS[2]])
    assert result.passed == 2
    assert result.failures[0]["value"] == 250


def test_in_set_accuracy_rejects_unlisted_value():
    rule = _rule("R4", "plan", "accuracy", "in_set", params={"allowed": ["standard", "premium"]})
    result = evaluate_rule(rule, ROWS)
    assert result.passed == 2


def test_fresh_timeliness_uses_reference_time():
    rule = _rule("R5", "ts", "timeliness", "fresh", params={"max_age_hours": 24})
    result = evaluate_rule(rule, ROWS, reference_time=NOW)
    assert result.passed == 2  # the 30-hour-old row is stale


def test_cross_column_consistency_flags_cancelled_legacy():
    rule = _rule("R6", "plan", "consistency", "cross_column",
                 params={"predicate": lambda r: not (
                     r["status"] == "cancelled" and r["plan"] == "legacy")})
    result = evaluate_rule(rule, ROWS)
    assert result.passed == 2


def test_unique_flags_duplicate_ids():
    rows = [{"id": "A"}, {"id": "B"}, {"id": "A"}]
    result = evaluate_rule(_rule("R7", "id", "uniqueness", "unique"), rows)
    assert result.passed == 1  # only B is unique
    assert result.failures[0]["value"] == "A"


def test_unique_passes_when_all_distinct():
    result = evaluate_rule(_rule("R7", "id", "uniqueness", "unique"), ROWS)
    assert result.passed == 3 and result.passed_rule


def test_rule_fails_below_threshold():
    rule = _rule("R1", "email", "completeness", "not_null", threshold=0.95)
    result = evaluate_rule(rule, ROWS)
    assert not result.passed_rule


def test_rule_passes_at_threshold():
    rule = _rule("R1", "email", "completeness", "not_null", threshold=0.5)
    result = evaluate_rule(rule, ROWS)
    assert result.passed_rule


def test_empty_dataset_scores_perfect():
    quality = score_dataset("ds", "team", [], [_rule("R1", "email", "completeness", "not_null")])
    assert quality.overall_score == 1.0 and quality.grade == "Pass"


def test_score_dataset_grades_dimensions():
    rules = [
        _rule("R1", "email", "completeness", "not_null", threshold=0.95),
        _rule("R7", "id", "uniqueness", "unique", threshold=1.0),
    ]
    quality = score_dataset("ds", "team", ROWS, rules)
    dims = {d.dimension: d for d in quality.dimensions}
    assert dims["completeness"].grade == "Fail"  # 2/3 < 0.80
    assert dims["uniqueness"].grade == "Pass"
    assert quality.grade == "Watch"  # overall (2/3 + 1)/2 = 0.833


def test_open_remediations_one_ticket_per_failing_rule():
    rules = [_rule("R1", "email", "completeness", "not_null", threshold=0.95, severity="major"),
             _rule("R7", "id", "uniqueness", "unique", threshold=1.0, severity="critical")]
    quality = score_dataset("ds", "team", ROWS, rules)
    tickets = open_remediations(quality)
    assert len(tickets) == 1  # only the completeness rule fails
    assert tickets[0].escalation_level == "data_owner"


def test_critical_failure_starts_at_steward():
    rules = [_rule("R3", "age", "accuracy", "in_range", threshold=1.0,
                   severity="critical", params={"low": 0, "high": 120})]
    rows = [{**ROWS[0], "age": 250}]
    quality = score_dataset("ds", "team", rows, rules)
    tickets = open_remediations(quality)
    assert tickets[0].escalation_level == "steward"


def test_escalation_moves_up_after_sla_breach():
    ticket = open_remediations(score_dataset(
        "ds", "team", ROWS,
        [_rule("R1", "email", "completeness", "not_null", threshold=0.95, severity="major")]))[0]
    ticket.age(15).escalate()  # major SLA is 14 days
    assert ticket.escalation_level == "steward"
    ticket.age(15).escalate()
    assert ticket.escalation_level == "governance_council"


def test_no_escalation_within_sla():
    ticket = open_remediations(score_dataset(
        "ds", "team", ROWS,
        [_rule("R1", "email", "completeness", "not_null", threshold=0.95, severity="major")]))[0]
    ticket.age(14).escalate()  # exactly at the major SLA: no escalation
    assert ticket.escalation_level == "data_owner"


def test_invalid_dimension_rejected():
    with pytest.raises(ValueError):
        _rule("RX", "email", "freshness", "not_null")


def test_invalid_check_kind_rejected():
    with pytest.raises(ValueError):
        _rule("RX", "email", "completeness", "is_pretty")


def test_invalid_threshold_rejected():
    with pytest.raises(ValueError):
        _rule("RX", "email", "completeness", "not_null", threshold=1.5)


def test_fresh_with_iso_string_timestamp():
    rows = [{"ts": "2026-12-08T07:30:00"}, {"ts": "2026-12-07T01:00:00"}]
    rule = _rule("R5", "ts", "timeliness", "fresh", params={"max_age_hours": 24})
    result = evaluate_rule(rule, rows, reference_time=NOW)
    assert result.passed == 1
