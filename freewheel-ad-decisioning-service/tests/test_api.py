"""Tests for the REST/Lambda API layer added Dec 10, 2026 (Comcast R445138)."""
import json

from ad_decisioning.api import DecisionApi, make_lambda_handler, validate_decide_payload
from ad_decisioning.models import LineItem
from ad_decisioning.service import DecisionService


def _api():
    items = [
        LineItem(
            line_item_id="LI-1", campaign_id="C-1", name="CTV sports",
            cpm_bid=30.0, daily_budget=500.0,
            devices=frozenset({"ctv"}), genres=frozenset({"sports"}),
            geos=frozenset({"US"}), daypart_start=0, daypart_end=24,
            frequency_cap=3,
        )
    ]
    return DecisionApi(DecisionService(items))


def _event(method, path, body=None):
    return {"httpMethod": method, "path": path,
            "body": json.dumps(body) if body is not None else None}


VALID = {"request_id": "R1", "user_id": "U1", "device": "ctv", "geo": "US",
         "genre": "sports", "hour": 20}


def test_health_and_summary_routes():
    api = _api()
    health = api.handle(_event("GET", "/health"))
    assert health["statusCode"] == 200
    assert json.loads(health["body"]) == {"status": "ok", "line_items": 1}
    summary = api.handle(_event("GET", "/summary"))
    assert json.loads(summary["body"])["requests"] == 0


def test_decide_serves_winner_with_price():
    api = _api()
    resp = api.handle(_event("POST", "/decide", VALID))
    body = json.loads(resp["body"])
    assert resp["statusCode"] == 200
    assert body["line_item_id"] == "LI-1"
    assert body["price"] == 0.03
    assert body["reason"] == "served"


def test_decide_unfilled_names_reason():
    api = _api()
    resp = api.handle(_event("POST", "/decide", {**VALID, "genre": "kids"}))
    body = json.loads(resp["body"])
    assert resp["statusCode"] == 200
    assert body["line_item_id"] is None
    assert body["reason"].startswith("unfilled:")


def test_validation_collects_all_errors():
    request, errors = validate_decide_payload(
        {"request_id": "", "user_id": "U1", "device": "fridge",
         "geo": "US", "genre": "sports", "hour": 25}
    )
    assert request is None
    assert len(errors) == 3


def test_missing_fields_and_bad_json_return_400():
    api = _api()
    resp = api.handle(_event("POST", "/decide", {"request_id": "R1"}))
    assert resp["statusCode"] == 400
    assert len(json.loads(resp["body"])["errors"]) == 5
    bad = api.handle({"httpMethod": "POST", "path": "/decide", "body": "{nope"})
    assert bad["statusCode"] == 400


def test_unknown_route_404_and_lambda_handler_shape():
    handler = make_lambda_handler(_api())
    assert handler(_event("DELETE", "/decide"))["statusCode"] == 404
    resp = handler(_event("POST", "/decide", VALID), context=None)
    assert resp["headers"]["Content-Type"] == "application/json"
    assert resp["statusCode"] == 200
