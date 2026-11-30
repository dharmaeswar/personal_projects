"""Source contracts: validate each record before it reaches staging.

A contract lists required fields and typed rules per source. A record
that fails is quarantined with the named reason — never silently
dropped and never loaded into the warehouse.
"""
from __future__ import annotations

REQUIRED = {
    "salesforce_opportunity": ["opportunity_id", "account_id", "name", "stage",
                               "amount_usd", "created_date", "close_date"],
    "hubspot_contact": ["contact_id", "account_id", "email", "role", "created_date"],
    "amplitude_usage_event": ["event_id", "account_id", "event_type", "event_date", "tokens"],
    "billing_invoice": ["invoice_id", "account_id", "invoice_date", "amount_usd",
                        "status", "period"],
}

VALID_STAGES = {"Prospecting", "Qualification", "Proposal", "Negotiation",
                "Closed Won", "Closed Lost"}
VALID_STATUSES = {"paid", "open", "void", "overdue"}


def validate_record(source, record):
    """Return a list of failure reasons; empty means the record passes."""
    reasons = []
    for field in REQUIRED.get(source, []):
        if record.get(field) in (None, ""):
            reasons.append(f"missing required field: {field}")
    if source == "salesforce_opportunity":
        if record.get("stage") not in VALID_STAGES:
            reasons.append(f"unknown stage: {record.get('stage')}")
        amt = record.get("amount_usd")
        if amt is not None and (not isinstance(amt, (int, float)) or amt < 0):
            reasons.append(f"amount_usd must be >= 0, got {amt!r}")
        for f in ("created_date", "close_date"):
            if record.get(f) and record["close_date"] < record["created_date"]:
                reasons.append("close_date before created_date")
                break
    if source == "billing_invoice":
        if record.get("status") not in VALID_STATUSES:
            reasons.append(f"unknown invoice status: {record.get('status')}")
        amt = record.get("amount_usd")
        if amt is not None and (not isinstance(amt, (int, float)) or amt < 0):
            reasons.append(f"amount_usd must be >= 0, got {amt!r}")
    if source == "amplitude_usage_event":
        toks = record.get("tokens")
        if toks is not None and (not isinstance(toks, int) or toks < 0):
            reasons.append(f"tokens must be a non-negative integer, got {toks!r}")
    if source == "hubspot_contact":
        email = record.get("email") or ""
        if "@" not in email:
            reasons.append(f"invalid email: {email!r}")
    return reasons


def validate_batch(source, records):
    """Split a batch into (good, quarantined) where quarantined is a list
    of (record, reasons) pairs."""
    good, quarantined = [], []
    seen = set()
    id_field = {"salesforce_opportunity": "opportunity_id",
                "hubspot_contact": "contact_id",
                "amplitude_usage_event": "event_id",
                "billing_invoice": "invoice_id"}[source]
    for rec in records:
        reasons = validate_record(source, rec)
        key = rec.get(id_field)
        if key in seen:
            reasons.append(f"duplicate {id_field}: {key}")
        seen.add(key)
        if reasons:
            quarantined.append((rec, reasons))
        else:
            good.append(rec)
    return good, quarantined
