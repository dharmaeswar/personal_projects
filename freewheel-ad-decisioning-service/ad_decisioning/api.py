"""REST / AWS Lambda-shaped API layer (added Dec 10, 2026).

Built for the Comcast (FreeWheel) Entry Level Software Engineer role
R445138, whose JD lists AWS, C++, Go and Java. This module adds the
service boundary an entry-level backend engineer would own: an
API-Gateway-style event handler (``lambda_handler``) routing
``POST /decide``, ``GET /health`` and ``GET /summary``, with strict
request validation and JSON error bodies.

Honesty note: the handler mirrors the AWS Lambda + API Gateway
contract locally (event dict in, ``statusCode``/``body`` out) using
only the standard library. No AWS account is called and no cloud
deployment is claimed. All campaigns and requests are synthetic.
"""
from __future__ import annotations

import json

from .models import AdRequest
from .service import DecisionService

DEVICES = {"ctv", "mobile", "desktop"}
REQUIRED_FIELDS = ("request_id", "user_id", "device", "geo", "genre", "hour")


def _response(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }


def validate_decide_payload(payload: object) -> tuple[AdRequest | None, list[str]]:
    """Validate a /decide JSON body; return (request, errors)."""
    if not isinstance(payload, dict):
        return None, ["body must be a JSON object"]
    errors: list[str] = []
    for field_name in REQUIRED_FIELDS:
        if field_name not in payload:
            errors.append(f"missing field: {field_name}")
    if errors:
        return None, errors
    for field_name in ("request_id", "user_id", "geo", "genre"):
        if not isinstance(payload[field_name], str) or not payload[field_name].strip():
            errors.append(f"{field_name} must be a non-empty string")
    if payload["device"] not in DEVICES:
        errors.append(f"device must be one of {sorted(DEVICES)}")
    hour = payload["hour"]
    if not isinstance(hour, int) or isinstance(hour, bool) or not 0 <= hour <= 23:
        errors.append("hour must be an integer 0-23")
    pod_slots = payload.get("pod_slots", 1)
    if not isinstance(pod_slots, int) or isinstance(pod_slots, bool) or pod_slots < 1:
        errors.append("pod_slots must be a positive integer")
    elapsed = payload.get("elapsed_fraction", 0.5)
    if not isinstance(elapsed, (int, float)) or not 0.0 <= float(elapsed) <= 1.0:
        errors.append("elapsed_fraction must be between 0 and 1")
    if errors:
        return None, errors
    return (
        AdRequest(
            request_id=payload["request_id"],
            user_id=payload["user_id"],
            device=payload["device"],
            geo=payload["geo"],
            genre=payload["genre"],
            hour=hour,
            pod_slots=pod_slots,
        ),
        [],
    )


class DecisionApi:
    """Routes API-Gateway-style events to a DecisionService."""

    def __init__(self, service: DecisionService) -> None:
        self.service = service

    def handle(self, event: dict) -> dict:
        method = str(event.get("httpMethod", "")).upper()
        path = str(event.get("path", ""))
        if method == "GET" and path == "/health":
            return _response(200, {"status": "ok", "line_items": len(self.service.line_items)})
        if method == "GET" and path == "/summary":
            return _response(200, self.service.summary())
        if method == "POST" and path == "/decide":
            return self._decide(event)
        return _response(404, {"error": f"no route for {method} {path}"})

    def _decide(self, event: dict) -> dict:
        raw = event.get("body") or "{}"
        try:
            payload = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            return _response(400, {"errors": ["body is not valid JSON"]})
        request, errors = validate_decide_payload(payload)
        if errors or request is None:
            return _response(400, {"errors": errors})
        decision = self.service.decide(
            request, elapsed_fraction=float(payload.get("elapsed_fraction", 0.5))
        )
        return _response(
            200,
            {
                "request_id": decision.request_id,
                "line_item_id": decision.line_item_id,
                "campaign_id": decision.campaign_id,
                "price": decision.price,
                "reason": decision.reason,
            },
        )


def make_lambda_handler(api: DecisionApi):
    """Return an AWS Lambda-style handler(event, context) callable."""

    def lambda_handler(event: dict, context: object = None) -> dict:
        return api.handle(event)

    return lambda_handler
