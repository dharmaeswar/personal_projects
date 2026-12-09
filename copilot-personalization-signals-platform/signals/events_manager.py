"""Events Manager: conversion-event schemas, test-event verification,
activity diagnostics and a plain HTML troubleshooting surface.

This is the advertiser-facing half of a signals platform: an advertiser
sets up conversion tracking (standard events such as Purchase or
SignUp), sends a test event to prove the integration works, and checks
an activity view to see whether events are arriving, what was dropped
and why, and how to fix it. Everything is deterministic and seeded;
no real advertiser, pixel or conversion data is involved.

The module builds on the existing pipeline instead of duplicating it:
base validation and dedupe come from ``signals.ingest``, consent from
``signals.privacy``. It adds only the conversion-event schema layer,
the verify-then-confirm test flow, the per-user activity summary and
the HTML rendering of that summary.
"""
from __future__ import annotations

import html
from datetime import datetime, timedelta

from .ingest import validate_event
from .models import EVENT_TYPES

# Standard advertiser conversion events and the payload fields each
# one must carry. Mirrors the standard-event catalog an ads platform
# publishes (PageVisit, ViewContent, AddToCart, Purchase, SignUp, Lead);
# the names and required fields are the contract an integration is
# checked against, not a claim about any real platform's catalog.
CONVERSION_EVENTS: dict[str, tuple[str, ...]] = {
    "PageVisit": ("url",),
    "ViewContent": ("content_id",),
    "AddToCart": ("content_id", "value", "currency"),
    "Purchase": ("value", "currency", "order_id"),
    "SignUp": ("method",),
    "Lead": ("lead_id",),
}

# The platform event types a conversion event maps onto for storage.
# Purchase / AddToCart / ViewContent are product-usage signals; a
# sign-up or lead is an experimentation-adjacent identity signal only
# in the sense that it is counted, never that it changes experiment arms.
CONVERSION_TO_EVENT_TYPE = {
    "PageVisit": "telemetry",
    "ViewContent": "product_usage",
    "AddToCart": "product_usage",
    "Purchase": "product_usage",
    "SignUp": "experimentation",
    "Lead": "experimentation",
}

STALE_AFTER = timedelta(hours=1)


def validate_conversion_event(raw: dict, now: datetime | None = None) -> list[str]:
    """Schema-check one conversion event.

    Runs the base event validation first, then the conversion schema:
    the conversion name must be known, its required payload fields must
    be present, and a monetary value must be a positive number.
    Returns the list of problems (empty = valid).
    """
    problems = validate_event(raw, now=now)
    if problems:
        return problems
    payload = raw.get("payload") or {}
    name = payload.get("conversion_event")
    if not name:
        return ["missing conversion_event"]
    if name not in CONVERSION_EVENTS:
        return [f"unknown conversion_event {name!r}"]
    for field_name in CONVERSION_EVENTS[name]:
        if payload.get(field_name) in (None, ""):
            problems.append(f"missing {field_name} for {name}")
    value = payload.get("value")
    if value is not None and (not isinstance(value, (int, float)) or value <= 0):
        problems.append("value must be a positive number")
    currency = payload.get("currency")
    if currency is not None and (not isinstance(currency, str) or len(currency) != 3):
        problems.append("currency must be a 3-letter code")
    return problems


def to_platform_event(raw: dict) -> dict:
    """Map a conversion event onto a platform event row for ingest."""
    payload = dict(raw.get("payload") or {})
    name = payload.get("conversion_event")
    return {**raw, "event_type": CONVERSION_TO_EVENT_TYPE[name]}


def verify_test_event(server, raw: dict, now: datetime | None = None) -> dict:
    """Send one test event and confirm it arrived intact.

    Steps, each recorded as a check: (1) the conversion schema passes,
    (2) ingest accepts the row, (3) the event id is present in the store
    afterwards. A failure at any step reports the reason instead of
    claiming the integration works. The test event is a real row in the
    store (marked ``test_event: True`` in its payload) so the advertiser
    can see it in the activity view and filter it out of reporting.
    """
    now = now or datetime.now()
    checks: list[dict] = []
    problems = validate_conversion_event(raw, now=now)
    checks.append({"check": "schema", "passed": not problems, "reasons": problems})
    if problems:
        return {"status": "failed", "checks": checks}
    platform_raw = to_platform_event(raw)
    platform_raw["payload"] = {**platform_raw["payload"], "test_event": True}
    accepted, quarantined = server.ingest_one(platform_raw)
    ingest_ok = bool(accepted) and not quarantined
    checks.append({"check": "ingest", "passed": ingest_ok,
                   "reasons": [r for q in quarantined for r in q["reasons"]]})
    if not ingest_ok:
        return {"status": "failed", "checks": checks}
    arrived = any(e.event_id == raw["event_id"] for e in server.store.events())
    checks.append({"check": "arrival", "passed": arrived,
                   "reasons": [] if arrived else ["event not found in store after ingest"]})
    return {"status": "verified" if arrived else "failed", "checks": checks}


def diagnose_user(server, user_id: str, now: datetime | None = None) -> dict:
    """Activity summary for one advertiser/user: counts by event type,
    first and last arrival, staleness, and withheld (non-consented)
    categories. Built only from stored events and the consent record,
    so it never invents activity that did not arrive.
    """
    now = now or datetime.now()
    events = [e for e in server.store.events() if e.user_id == user_id]
    by_type: dict[str, int] = {t: 0 for t in EVENT_TYPES}
    for event in events:
        by_type[event.event_type] = by_type.get(event.event_type, 0) + 1
    timestamps = [e.parsed_time() for e in events]
    last_seen = max(timestamps).isoformat() if timestamps else None
    first_seen = min(timestamps).isoformat() if timestamps else None
    stale = bool(timestamps) and (now - max(timestamps)) > STALE_AFTER
    consent = server.consents.get(user_id)
    withheld: list[str] = []
    if consent is not None:
        from .privacy import category_of
        withheld = sorted({category_of(e.event_type) for e in events
                           if not consent.allows(category_of(e.event_type))})
    return {"user_id": user_id, "total_events": len(events),
            "by_type": by_type, "first_seen": first_seen,
            "last_seen": last_seen, "stale": stale,
            "withheld_categories": withheld,
            "hints": troubleshooting_hints(len(events), stale, withheld)}


def troubleshooting_hints(total: int, stale: bool, withheld: list[str]) -> list[str]:
    """Plain-language next steps for the activity summary."""
    hints: list[str] = []
    if total == 0:
        hints.append("No events received yet — check the tracking snippet is installed on every page.")
    if stale:
        hints.append("No events in the last hour — check the integration is still sending and the site is reachable.")
    if withheld:
        hints.append("Some categories are withheld by consent — events in "
                     + ", ".join(withheld) + " are stored but never served.")
    if total > 0 and not stale and not withheld:
        hints.append("Events are arriving and in scope — no action needed.")
    return hints


def render_events_manager_html(user_id: str, summary: dict,
                               verification: dict | None = None) -> str:
    """Accessible HTML activity page for one advertiser/user.

    A plain server-rendered table — event type, count, first/last seen —
    plus the verification verdict and troubleshooting hints. No
    JavaScript, no external assets; all values are escaped.
    """
    rows = "".join(
        f"<tr><td>{html.escape(t)}</td><td>{n}</td></tr>"
        for t, n in summary["by_type"].items())
    hints = "".join(f"<li>{html.escape(h)}</li>" for h in summary["hints"])
    verdict = ""
    if verification is not None:
        status = html.escape(verification["status"])
        detail = "; ".join(
            f"{c['check']}: {'pass' if c['passed'] else 'fail'}"
            for c in verification["checks"])
        verdict = (f"<p>Test event: <strong>{status}</strong> "
                   f"({html.escape(detail)})</p>")
    return (
        "<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>Events Manager — {html.escape(user_id)}</title></head>"
        "<body><main>"
        f"<h1>Events Manager — {html.escape(user_id)}</h1>"
        f"{verdict}"
        f"<p>Total events: {summary['total_events']}</p>"
        f"<p>First seen: {html.escape(str(summary['first_seen']))}</p>"
        f"<p>Last seen: {html.escape(str(summary['last_seen']))}</p>"
        "<table><thead><tr><th>Event type</th><th>Count</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        f"<h2>Troubleshooting</h2><ul>{hints}</ul>"
        "</main></body></html>"
    )
