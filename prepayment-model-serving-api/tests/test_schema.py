"""Tests for request-schema validation: missing, mistyped, out-of-range."""

import pytest

from prepayment_serving.schema import ValidationError, validate_request

GOOD = {
    "loan_id": "LN-1", "wac": 7.5, "current_rate": 6.0,
    "loan_age_months": 36, "remaining_term_months": 324,
    "ltv": 0.80, "fico": 720, "balance": 400000.0,
}


def test_valid_request_passes_through():
    assert validate_request(dict(GOOD)) == GOOD


def test_missing_field_named():
    bad = dict(GOOD)
    del bad["fico"]
    with pytest.raises(ValidationError) as exc:
        validate_request(bad)
    assert exc.value.errors == {"fico": "missing required field"}


def test_fico_below_minimum_named():
    with pytest.raises(ValidationError) as exc:
        validate_request(dict(GOOD, fico=200))
    assert exc.value.errors["fico"] == "below minimum 300"


def test_ltv_above_maximum_named():
    with pytest.raises(ValidationError) as exc:
        validate_request(dict(GOOD, ltv=1.2))
    assert exc.value.errors["ltv"] == "above maximum 1.0"


def test_wrong_type_named():
    with pytest.raises(ValidationError) as exc:
        validate_request(dict(GOOD, loan_age_months="36"))
    assert "wrong type" in exc.value.errors["loan_age_months"]


def test_unknown_field_named():
    with pytest.raises(ValidationError) as exc:
        validate_request(dict(GOOD, nickname="x"))
    assert exc.value.errors["nickname"] == "unknown field"


def test_non_object_body_rejected():
    with pytest.raises(ValidationError) as exc:
        validate_request(["not", "an", "object"])
    assert exc.value.errors["request"] == "request body must be a JSON object"
