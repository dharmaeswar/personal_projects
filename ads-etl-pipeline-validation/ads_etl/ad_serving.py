"""Ad creation and serving flows for Reddit Ads.

The Ads posting's backend is ad creation and serving: own the APIs,
schema design, data models and storage layers behind reliable ad
delivery; design scalable services for new formats and experimentation;
own reliability through observability, incident debugging, test
coverage and on-call. This module models that backend in plain Python
(standard library only) on top of the pipeline's own event model:

- **Creation** — ``create_ad`` validates a new ad (budget, bid, format,
  targeting) and stores it; duplicate ad ids and invalid values are
  rejected before anything is stored.
- **Serving** — ``serve_ad`` picks the best eligible ad for a request:
  active, targeting matches, daily budget not spent. Ranking is by bid.
  Every serve records an impression event, so delivery is traceable.
- **Experimentation** — ``assign_variant`` deterministically assigns a
  request to an experiment variant from the user id, so the same user
  always sees the same variant.
- **Events** — ``record_event`` validates impression/click events; a
  click is rejected when it has no matching impression, so clicks can
  never exceed impressions.
- **Dashboards** — ``build_dashboard`` rolls served events up by
  campaign and format (impressions, clicks, CTR, spend from clicks x
  CPC), the same shape the pipeline's gold layer validates.
- **Observability** — ``metrics_summary`` (requests, served, errors,
  CTR) and ``debug_ad`` (the full event trace for one ad id) are the
  inputs an on-call engineer reaches for first.

Honest limits: this is an in-memory model, not a production ad server.
There is no Go, Scala or Thrift here — those are JD skills Dharma has
not used, so they are NOT claimed on the resume and stay flagged as
gaps in the package's NOTES.md. The "REST API" is a plain-Python
request/response handler layer (dicts in, dicts out), not an HTTP
server; the serving logic is what it demonstrates.
"""

from __future__ import annotations

import hashlib

FORMATS = {"display", "video", "native"}
EVENT_TYPES = {"impression", "click"}


class AdError(ValueError):
    """Raised when an ad, request or event is invalid."""


# --- Creation ------------------------------------------------------------

def create_ad(ads: dict, *, ad_id: str, campaign_id: str,
              advertiser: str, bid: float, daily_budget: float,
              ad_format: str = "display",
              targeting: dict | None = None) -> dict:
    """Validate and store a new ad.

    ``ads`` maps ad_id -> ad record. Rejects duplicate ids, non-positive
    bid or budget, unknown formats, and empty ids. The ad starts active
    with zero spend.
    """
    if not ad_id or not campaign_id or not advertiser:
        raise AdError("ad_id, campaign_id and advertiser must be non-empty")
    if ad_id in ads:
        raise AdError(f"ad already exists: {ad_id!r}")
    if bid <= 0:
        raise AdError(f"bid must be positive, got {bid}")
    if daily_budget <= 0:
        raise AdError(f"daily_budget must be positive, got {daily_budget}")
    if ad_format not in FORMATS:
        raise AdError(f"unsupported ad format: {ad_format!r}")
    record = {
        "ad_id": ad_id,
        "campaign_id": campaign_id,
        "advertiser": advertiser,
        "bid": bid,
        "daily_budget": daily_budget,
        "format": ad_format,
        "targeting": dict(targeting or {}),
        "active": True,
        "spend": 0.0,
    }
    ads[ad_id] = record
    return record


def deactivate_ad(ads: dict, ad_id: str) -> dict:
    """Pause an ad so serving skips it (KeyError if unknown)."""
    ads[ad_id]["active"] = False
    return ads[ad_id]


# --- Experimentation -----------------------------------------------------

def assign_variant(user_id: str, experiment: str,
                   variants: tuple[str, ...] = ("control", "treatment")) -> str:
    """Deterministically assign a user to an experiment variant.

    A SHA-256 hash of ``experiment:user_id`` picks the variant, so the
    same user always lands in the same arm — the property an experiment
    needs to be readable.
    """
    digest = hashlib.sha256(f"{experiment}:{user_id}".encode("utf-8")).hexdigest()
    return variants[int(digest, 16) % len(variants)]


# --- Serving -------------------------------------------------------------

def _targeting_matches(ad: dict, request: dict) -> bool:
    wanted = ad.get("targeting", {})
    attrs = request.get("attributes", {})
    return all(attrs.get(key) == value for key, value in wanted.items())


def _eligible_ads(ads: dict, request: dict) -> list[dict]:
    eligible = []
    for ad in ads.values():
        if not ad["active"]:
            continue
        if ad["spend"] >= ad["daily_budget"]:
            continue
        if not _targeting_matches(ad, request):
            continue
        eligible.append(ad)
    return eligible


def serve_ad(ads: dict, events: list, request: dict,
             experiment: str | None = None) -> dict | None:
    """Serve the best eligible ad for a request, or None when none fits.

    Eligible ads rank by bid, highest first. Serving records an
    impression event only — spend is booked per click in
    ``record_event``, which is what enforces the daily budget. When
    ``experiment`` is given, the response carries the assigned variant.
    A request with no eligible ad returns a response with ``no_fill``
    set and no event recorded.
    """
    eligible = _eligible_ads(ads, request)
    response: dict = {
        "request_id": request.get("request_id", "req-unknown"),
        "served_ad_id": None,
        "variant": None,
        "no_fill": len(eligible) == 0,
    }
    if experiment is not None:
        response["variant"] = assign_variant(
            str(request.get("user_id", "anon")), experiment)
    if not eligible:
        return response
    chosen = max(eligible, key=lambda ad: ad["bid"])
    response["served_ad_id"] = chosen["ad_id"]
    events.append({
        "event_id": f"imp-{response['request_id']}",
        "event_type": "impression",
        "ad_id": chosen["ad_id"],
        "campaign_id": chosen["campaign_id"],
        "format": chosen["format"],
        "variant": response["variant"],
    })
    return response


# --- Events --------------------------------------------------------------

def record_event(events: list, *, ad_id: str, campaign_id: str,
                 event_type: str, cpc: float = 0.0,
                 ad_format: str = "display",
                 ads: dict | None = None) -> dict:
    """Record an impression or click event.

    A click is rejected when there is no matching impression for the ad
    yet, so clicks can never exceed impressions. A click books its CPC
    onto the ad's spend (when ``ads`` is passed), which is what enforces
    the daily budget in serving. Click spend (clicks x CPC) is returned
    on the event for the dashboard rollup.
    """
    if event_type not in EVENT_TYPES:
        raise AdError(f"unsupported event type: {event_type!r}")
    if event_type == "click":
        impressions = sum(1 for e in events
                          if e["ad_id"] == ad_id
                          and e["event_type"] == "impression")
        clicks = sum(1 for e in events
                     if e["ad_id"] == ad_id
                     and e["event_type"] == "click")
        if clicks >= impressions:
            raise AdError(f"click without a matching impression for {ad_id!r}")
    event = {
        "event_id": f"{event_type}-{ad_id}-{len(events) + 1}",
        "event_type": event_type,
        "ad_id": ad_id,
        "campaign_id": campaign_id,
        "format": ad_format,
        "spend_usd": cpc if event_type == "click" else 0.0,
    }
    events.append(event)
    if event_type == "click" and ads is not None and ad_id in ads:
        ads[ad_id]["spend"] = round(ads[ad_id]["spend"] + cpc, 2)
    return event


# --- Dashboards + observability ------------------------------------------

def build_dashboard(events: list) -> list[dict]:
    """Roll served events up by (campaign, format): impressions, clicks, CTR, spend."""
    groups: dict[tuple[str, str], dict] = {}
    for event in events:
        key = (event["campaign_id"], event["format"])
        group = groups.setdefault(key, {
            "campaign_id": event["campaign_id"],
            "format": event["format"],
            "impressions": 0, "clicks": 0, "spend_usd": 0.0,
        })
        if event["event_type"] == "impression":
            group["impressions"] += 1
        elif event["event_type"] == "click":
            group["clicks"] += 1
            group["spend_usd"] += event.get("spend_usd", 0.0)
    rows = []
    for group in sorted(groups.values(),
                        key=lambda g: (g["campaign_id"], g["format"])):
        impressions = group["impressions"]
        group["ctr"] = round(group["clicks"] / impressions, 4) if impressions else 0.0
        group["spend_usd"] = round(group["spend_usd"], 2)
        rows.append(group)
    return rows


def metrics_summary(events: list, requests: int) -> dict:
    """Serving health: requests, served impressions, clicks, CTR, error rate."""
    impressions = sum(1 for e in events if e["event_type"] == "impression")
    clicks = sum(1 for e in events if e["event_type"] == "click")
    return {
        "requests": requests,
        "served": impressions,
        "clicks": clicks,
        "ctr": round(clicks / impressions, 4) if impressions else 0.0,
        "no_fill_rate": round((requests - impressions) / requests, 4) if requests else 0.0,
    }


def debug_ad(ad_id: str, events: list) -> dict:
    """The full event trace for one ad id, in order — the on-call first step."""
    trace = [e for e in events if e["ad_id"] == ad_id]
    return {
        "ad_id": ad_id,
        "event_count": len(trace),
        "impressions": sum(1 for e in trace if e["event_type"] == "impression"),
        "clicks": sum(1 for e in trace if e["event_type"] == "click"),
        "trace": trace,
    }


def runbook_lines() -> list[str]:
    """On-call checklist for the ad serving path."""
    return [
        "1. Check metrics_summary: a rising no_fill_rate means no eligible ads, not a crash.",
        "2. debug_ad on the affected ad id: impressions without clicks is a ranking problem, not delivery.",
        "3. An ad with spend at its daily budget is paused by design — check the budget before paging anyone.",
        "4. A click rejected without an impression is a client bug: the event never enters the pipeline.",
        "5. Dashboard CTR of 0.0 with impressions present means the click path, not the serve path, is broken.",
    ]
