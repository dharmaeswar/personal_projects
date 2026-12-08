"""Tests for transforms (concat, pivot, conditional, join) and ingestion."""

from selfservice import ingest, transforms
from selfservice.models import TransformRule

CSV = """cust_id,first_name,last_name,plan,premium
C001,Ada,Lovelace,GOLD,120.50
C002,Grace,Hopper,SILVER,95.00
C003,Ada,Lovelace,,bad
"""


def test_parse_csv_infers_types_and_reports_ragged_rows():
    fields, rows, errors = ingest.parse_csv(CSV)
    assert len(rows) == 3
    by_name = {f.name: f for f in fields}
    assert by_name["premium"].inferred_type.value == "string"  # "bad" breaks numeric
    assert by_name["cust_id"].inferred_type.value == "string"
    assert errors == []


def test_parse_csv_rejects_headerless_input():
    try:
        ingest.parse_csv("")
    except ValueError as exc:
        assert "header" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_concat_rule():
    rule = TransformRule(kind="concat", output_field="client_name",
                         inputs=["first_name", "last_name"])
    rows = [{"first_name": "Ada", "last_name": "Lovelace"}]
    out = transforms.apply_rule(rule, rows)
    assert out[0]["client_name"] == "Ada Lovelace"


def test_conditional_rule():
    rule = TransformRule(kind="conditional", output_field="tier",
                         expression="HIGH | STANDARD", condition="premium >= 100")
    rows = [{"premium": "120.50"}, {"premium": "95.00"}]
    out = transforms.apply_rule(rule, rows)
    assert out[0]["tier"] == "HIGH"
    assert out[1]["tier"] == "STANDARD"


def test_pivot_rule():
    rule = TransformRule(kind="pivot", output_field="",
                         inputs=["client_id", "month", "premium"])
    rows = [
        {"client_id": "C001", "month": "JAN", "premium": "100"},
        {"client_id": "C001", "month": "FEB", "premium": "110"},
        {"client_id": "C002", "month": "JAN", "premium": "90"},
    ]
    out = transforms.apply_rule(rule, rows)
    by_id = {r["client_id"]: r for r in out}
    assert by_id["C001"]["premium_JAN"] == "100"
    assert by_id["C001"]["premium_FEB"] == "110"
    assert by_id["C002"]["premium_JAN"] == "90"


def test_join_keeps_left_rows_and_prefixes_collisions():
    left = [{"client_id": "C001", "plan": "GOLD"}, {"client_id": "C009", "plan": "BRONZE"}]
    right = [{"client_id": "C001", "plan": "GOLD-PLUS", "region": "TX"}]
    out = transforms.apply_join(left, right, "client_id", "client_id")
    assert out[0]["plan"] == "GOLD"
    assert out[0]["right_plan"] == "GOLD-PLUS"
    assert out[0]["region"] == "TX"
    assert out[1]["client_id"] == "C009"  # unmatched left row kept
    assert "region" not in out[1]


def test_unknown_transform_kind_rejected():
    rule = TransformRule(kind="explode", output_field="x")
    try:
        transforms.apply_rule(rule, [{"a": "1"}])
    except ValueError as exc:
        assert "unknown transform kind" in str(exc)
    else:
        raise AssertionError("expected ValueError")
