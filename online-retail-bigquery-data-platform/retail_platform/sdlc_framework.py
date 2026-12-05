"""Data-thinking-in-SDLC framework: event contracts for new product work.

Mirrors the framework Thumbtack's JD asks for: integrating data-thinking
into the software development lifecycle so product teams ship events
that are already governed. Before a new event ships, its contract is
reviewed here: naming, required fields, types, PII handling, an owner,
and a retention window. A proposal with gaps is returned for fixes,
never silently accepted.
"""
import json
import re
from pathlib import Path

ALLOWED_TYPES = {"string", "integer", "float", "boolean", "timestamp",
                 "date"}
BASE_FIELDS = {"event_id": "string", "event_ts": "timestamp"}
MIN_RETENTION_DAYS = 30
MAX_RETENTION_DAYS = 2555  # 7 years

# Contracts already in production (event -> fields). A proposal that
# duplicates one of these names is a rename, not a new event.
EXISTING_EVENTS = {
    "order_placed": {"order_id": "string", "customer_id": "string",
                     "product_id": "string", "quantity": "integer",
                     "unit_price": "float", "channel": "string"},
    "click": {"event_id": "string", "customer_id": "string",
              "session_id": "string", "event_type": "string",
              "product_id": "string", "device": "string"},
    "inventory_snapshot": {"product_id": "string", "store_id": "string",
                           "on_hand": "integer", "snapshot_ts": "timestamp"},
}


def review_new_event(proposal):
    """Review a proposed new product event. Returns {approved, findings}.

    proposal: {"name": str, "fields": {name: type}, "owner": str,
               "retention_days": int, "pii_fields": [str],
               "pii_handling": {field: str}, "description": str}.
    Every finding names the gap in plain words; approved is True only
    when there are no findings.
    """
    findings = []
    name = proposal.get("name") or ""
    fields = proposal.get("fields") or {}
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        findings.append("event name must be snake_case, starting with a letter")
    if name in EXISTING_EVENTS:
        findings.append(f"event {name!r} already exists; this is a change, not a new event")
    for base, btype in BASE_FIELDS.items():
        if base not in fields:
            findings.append(f"missing required base field: {base}")
        elif fields[base] != btype:
            findings.append(
                f"base field {base} must be type {btype}, got {fields[base]}")
    for field, ftype in fields.items():
        if ftype not in ALLOWED_TYPES:
            findings.append(f"field {field!r} has unsupported type {ftype!r}")
    if not proposal.get("owner"):
        findings.append("no owner named; every event needs a owning team")
    retention = proposal.get("retention_days")
    if retention is None:
        findings.append("no retention window set")
    elif not (MIN_RETENTION_DAYS <= retention <= MAX_RETENTION_DAYS):
        findings.append(
            f"retention_days {retention} outside "
            f"{MIN_RETENTION_DAYS}..{MAX_RETENTION_DAYS}")
    pii_fields = proposal.get("pii_fields") or []
    handling = proposal.get("pii_handling") or {}
    for field in pii_fields:
        if field not in fields:
            findings.append(f"PII field {field!r} is not in the event fields")
        elif field not in handling:
            findings.append(
                f"PII field {field!r} has no handling declared "
                "(hash, tokenise, or drop before warehouse load)")
    if not proposal.get("description"):
        findings.append("no description; reviewers cannot tell what the event means")
    return {"event": name, "approved": not findings, "findings": findings}


def write_report(reviews, path):
    """Write the SDLC review summary JSON. Returns the report dict."""
    report = {
        "reviews": len(reviews),
        "approved": sum(1 for r in reviews if r["approved"]),
        "blocked": sum(1 for r in reviews if not r["approved"]),
        "details": reviews,
    }
    Path(path).write_text(json.dumps(report, indent=2) + "\n")
    return report
