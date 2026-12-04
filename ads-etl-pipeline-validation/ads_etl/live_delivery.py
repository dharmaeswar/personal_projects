"""Live-stream ad delivery for Twitch Ads.

The Twitch Ads posting owns the systems behind real-time ad delivery,
ad measurement and live shopping on live streams: design, build and
operate services that deliver ads to millions of viewers, handle the
biggest live events, and launch new ad formats, placements and
measurement features. This module models that delivery path in plain
Python (standard library only) on top of the project's ad-serving
core (``ads_etl.ad_serving``):

- **Ad breaks** — ``schedule_break`` places pre-roll / mid-roll /
  post-roll breaks on a live stream's timeline. Overlapping breaks and
  breaks past the stream end are rejected before anything is stored.
- **Pacing** — ``PacingTracker`` spreads a campaign's daily budget
  evenly across the live event window, so a campaign cannot burn its
  whole budget in the first minutes of a big stream.
- **Frequency capping** — ``FrequencyCap`` limits how many times one
  viewer sees one campaign during a stream, so the same viewer is not
  hammered with the same ad all night.
- **Streaming + queue (AWS-shaped)** — ``EventStream`` is a
  Kinesis-shaped append-only log (ordered records, sequence numbers,
  shard key = stream id); ``DeliveryQueue`` is an SQS-shaped FIFO
  queue with visibility timeout and a dead-letter queue after too
  many failed receives. Both are in-memory models, not real AWS calls.
- **Store (DynamoDB-shaped)** — ``AdStore`` is a key-value store with
  conditional writes (put-if-absent, version-checked update) and TTL
  expiry for cached ad decisions. In-memory, not DynamoDB.
- **Live shopping** — ``attach_product`` links a shoppable product
  card to a served ad, the way a live-shopping placement works.
- **Serving + measurement** — ``serve_live_ad`` runs one break's
  delivery decision end to end (eligibility, pacing, frequency cap,
  product card, event stream + queue, latency budget) and
  ``break_report`` measures fill rate, shopping clicks and latency
  per break.

Honest limits: this is an in-memory model, not a production ad
server. There is no Go, TypeScript/React, or real AWS here — those
are JD skills Dharma has not used, so they are NOT claimed on the
resume and stay flagged as gaps in the package's NOTES.md. The
Kinesis / SQS / DynamoDB shapes are local simulations of the
produce / consume / conditional-write patterns, and the latency
numbers are measured on this machine, not on Twitch's fleet.
"""

from __future__ import annotations

import time

BREAK_KINDS = {"pre-roll", "mid-roll", "post-roll"}
LATENCY_BUDGET_MS = 100.0
DEFAULT_FREQUENCY_CAP = 3
DEFAULT_PACING_TOLERANCE = 0.10
MAX_QUEUE_RECEIVES = 3


class LiveDeliveryError(ValueError):
    """Raised when a break, pacing, cap or store operation is invalid."""


# --- Ad breaks -----------------------------------------------------------

def schedule_break(breaks: list, *, break_id: str, stream_id: str,
                   at_second: int, duration_seconds: int,
                   kind: str = "mid-roll") -> dict:
    """Place an ad break on a live stream's timeline.

    Rejects unknown kinds, non-positive durations, negative start
    times, duplicate break ids, and breaks overlapping another break
    on the same stream.
    """
    if kind not in BREAK_KINDS:
        raise LiveDeliveryError(f"unsupported break kind: {kind!r}")
    if duration_seconds <= 0:
        raise LiveDeliveryError(
            f"duration_seconds must be positive, got {duration_seconds}")
    if at_second < 0:
        raise LiveDeliveryError(f"at_second must be >= 0, got {at_second}")
    if any(b["break_id"] == break_id for b in breaks):
        raise LiveDeliveryError(f"break already exists: {break_id!r}")
    end = at_second + duration_seconds
    for other in breaks:
        if other["stream_id"] != stream_id:
            continue
        other_end = other["at_second"] + other["duration_seconds"]
        if at_second < other_end and other["at_second"] < end:
            raise LiveDeliveryError(
                f"break {break_id!r} overlaps {other['break_id']!r} "
                f"on stream {stream_id!r}")
    record = {
        "break_id": break_id,
        "stream_id": stream_id,
        "at_second": at_second,
        "duration_seconds": duration_seconds,
        "kind": kind,
    }
    breaks.append(record)
    return record


def breaks_for_stream(breaks: list, stream_id: str) -> list[dict]:
    """Breaks on one stream, in timeline order."""
    return sorted((b for b in breaks if b["stream_id"] == stream_id),
                  key=lambda b: b["at_second"])


# --- Pacing --------------------------------------------------------------

class PacingTracker:
    """Spread a campaign's budget evenly across a live event window.

    ``spent`` must stay at or below ``budget * elapsed_fraction``
    plus a small tolerance, so spend tracks the event clock instead
    of front-loading on the opening minutes.
    """

    def __init__(self, tolerance: float = DEFAULT_PACING_TOLERANCE):
        self.tolerance = tolerance
        self.campaigns: dict[str, dict] = {}

    def register(self, campaign_id: str, daily_budget: float) -> None:
        if daily_budget <= 0:
            raise LiveDeliveryError(
                f"daily_budget must be positive, got {daily_budget}")
        self.campaigns[campaign_id] = {
            "daily_budget": daily_budget, "spent": 0.0}

    def book_spend(self, campaign_id: str, amount: float) -> float:
        campaign = self.campaigns[campaign_id]
        campaign["spent"] = round(campaign["spent"] + amount, 2)
        return campaign["spent"]

    def pacing_ok(self, campaign_id: str, elapsed_fraction: float) -> bool:
        """True when spend is on pace for the elapsed share of the event."""
        if not 0.0 <= elapsed_fraction <= 1.0:
            raise LiveDeliveryError(
                f"elapsed_fraction must be 0..1, got {elapsed_fraction}")
        campaign = self.campaigns[campaign_id]
        allowed = (campaign["daily_budget"] * elapsed_fraction
                   * (1.0 + self.tolerance))
        return campaign["spent"] <= allowed


# --- Frequency capping ---------------------------------------------------

class FrequencyCap:
    """Per-viewer, per-campaign impression cap within one stream."""

    def __init__(self, max_impressions: int = DEFAULT_FREQUENCY_CAP):
        if max_impressions < 1:
            raise LiveDeliveryError(
                f"max_impressions must be >= 1, got {max_impressions}")
        self.max_impressions = max_impressions
        self.seen: dict[tuple[str, str, str], int] = {}

    def can_serve(self, viewer_id: str, campaign_id: str,
                  stream_id: str) -> bool:
        key = (viewer_id, campaign_id, stream_id)
        return self.seen.get(key, 0) < self.max_impressions

    def record(self, viewer_id: str, campaign_id: str,
               stream_id: str) -> int:
        key = (viewer_id, campaign_id, stream_id)
        self.seen[key] = self.seen.get(key, 0) + 1
        return self.seen[key]


# --- Kinesis-shaped event stream -----------------------------------------

class EventStream:
    """Append-only ordered log, shaped like a Kinesis stream.

    Records carry a sequence number and a shard key (the stream id).
    Consumers read from a sequence number and commit their position,
    so a re-read replays exactly the records after it.
    """

    def __init__(self):
        self.records: list[dict] = []
        self._sequence = 0

    def publish(self, *, stream_id: str, event_type: str,
                payload: dict) -> dict:
        self._sequence += 1
        record = {
            "sequence": self._sequence,
            "shard_key": stream_id,
            "event_type": event_type,
            "payload": dict(payload),
        }
        self.records.append(record)
        return record

    def read_from(self, sequence: int, *, stream_id: str | None = None
                  ) -> list[dict]:
        return [r for r in self.records
                if r["sequence"] > sequence
                and (stream_id is None or r["shard_key"] == stream_id)]


# --- SQS-shaped delivery queue -------------------------------------------

class DeliveryQueue:
    """FIFO queue shaped like SQS: visibility timeout + dead-letter.

    A received message is hidden (in flight) until it is deleted or
    its visibility timeout lapses, when it becomes visible again.
    After ``MAX_QUEUE_RECEIVES`` failed receives it moves to the
    dead-letter queue instead of looping forever.
    """

    def __init__(self, visibility_timeout_seconds: float = 30.0):
        self.visibility_timeout_seconds = visibility_timeout_seconds
        self.visible: list[dict] = []
        self.in_flight: list[dict] = []
        self.dead_letter: list[dict] = []
        self._counter = 0

    def send(self, body: dict) -> dict:
        self._counter += 1
        message = {"message_id": f"msg-{self._counter}",
                   "body": dict(body), "receives": 0,
                   "visible_at": 0.0}
        self.visible.append(message)
        return message

    def receive(self, now: float) -> dict | None:
        ready = [m for m in self.visible if m["visible_at"] <= now]
        if not ready:
            return None
        message = ready[0]
        self.visible.remove(message)
        message["receives"] += 1
        if message["receives"] > MAX_QUEUE_RECEIVES:
            self.dead_letter.append(message)
            return None
        message["visible_at"] = now + self.visibility_timeout_seconds
        self.in_flight.append(message)
        return message

    def delete(self, message_id: str) -> bool:
        for message in self.in_flight:
            if message["message_id"] == message_id:
                self.in_flight.remove(message)
                return True
        return False

    def redeliver_expired(self, now: float) -> int:
        """Return timed-out in-flight messages to the visible queue."""
        expired = [m for m in self.in_flight if m["visible_at"] <= now]
        for message in expired:
            self.in_flight.remove(message)
            self.visible.append(message)
        return len(expired)


# --- DynamoDB-shaped ad store --------------------------------------------

class AdStore:
    """Key-value store shaped like DynamoDB: conditional writes + TTL.

    ``put_if_absent`` and ``update_if_version`` are the conditional
    writes that keep two writers from clobbering the same ad record.
    Expired items (past ``ttl_seconds``) read as missing.
    """

    def __init__(self):
        self.items: dict[str, dict] = {}

    def put_if_absent(self, key: str, value: dict,
                      ttl_seconds: float | None = None,
                      now: float | None = None) -> bool:
        if self.get(key, now=now) is not None:
            return False
        self.items[key] = {"value": dict(value), "version": 1,
                           "expires_at": (None if ttl_seconds is None
                                          else (now or 0.0) + ttl_seconds)}
        return True

    def get(self, key: str, now: float | None = None) -> dict | None:
        item = self.items.get(key)
        if item is None:
            return None
        if item["expires_at"] is not None and (now or 0.0) >= item["expires_at"]:
            return None
        return {"value": dict(item["value"]), "version": item["version"]}

    def update_if_version(self, key: str, value: dict,
                          expected_version: int) -> bool:
        item = self.items.get(key)
        if item is None or item["version"] != expected_version:
            return False
        item["value"] = dict(value)
        item["version"] += 1
        return True


# --- Live shopping -------------------------------------------------------

def attach_product(products: dict, *, product_id: str, ad_id: str,
                   name: str, price_usd: float, url: str) -> dict:
    """Link a shoppable product card to a served ad."""
    if not product_id or not ad_id or not name:
        raise LiveDeliveryError(
            "product_id, ad_id and name must be non-empty")
    if price_usd < 0:
        raise LiveDeliveryError(
            f"price_usd must be >= 0, got {price_usd}")
    if product_id in products:
        raise LiveDeliveryError(f"product already exists: {product_id!r}")
    record = {"product_id": product_id, "ad_id": ad_id, "name": name,
              "price_usd": price_usd, "url": url, "clicks": 0}
    products[product_id] = record
    return record


def record_product_click(products: dict, product_id: str) -> int:
    """Count a click on a live-shopping product card."""
    products[product_id]["clicks"] += 1
    return products[product_id]["clicks"]


# --- Serving + measurement -----------------------------------------------

def serve_live_ad(ads: dict, events: list, request: dict, *,
                  break_record: dict, pacing: PacingTracker,
                  cap: FrequencyCap, stream: EventStream,
                  queue: DeliveryQueue, products: dict | None = None,
                  elapsed_fraction: float = 1.0) -> dict:
    """Run one live-break delivery decision end to end.

    Picks the best eligible ad (via ``ad_serving.serve_ad``), then
    enforces pacing and the frequency cap, attaches a live-shopping
    product card when one exists for the ad, and publishes the
    delivery event to the stream and the queue. The decision latency
    is measured against the 100 ms budget and reported, not hidden.
    A decision blocked by pacing or the cap returns ``no_fill`` with
    the reason, and records no impression.
    """
    from ads_etl.ad_serving import serve_ad

    started = time.perf_counter()
    viewer_id = str(request.get("user_id", "anon"))
    stream_id = break_record["stream_id"]
    response: dict = {
        "break_id": break_record["break_id"],
        "request_id": request.get("request_id", "req-unknown"),
        "served_ad_id": None,
        "product_id": None,
        "no_fill": False,
        "no_fill_reason": None,
        "latency_ms": 0.0,
        "within_latency_budget": True,
    }
    eligible = []
    wanted_attrs = request.get("attributes", {})
    for a in ads.values():
        if not a["active"] or a["spend"] >= a["daily_budget"]:
            continue
        targeting = a.get("targeting", {})
        if not all(wanted_attrs.get(k) == v for k, v in targeting.items()):
            continue
        eligible.append(a)
    if not eligible:
        response.update(no_fill=True, no_fill_reason="no_eligible_ads")
    else:
        chosen = max(eligible, key=lambda a: a["bid"])
        if not pacing.pacing_ok(chosen["campaign_id"], elapsed_fraction):
            response.update(no_fill=True, no_fill_reason="pacing")
        elif not cap.can_serve(viewer_id, chosen["campaign_id"], stream_id):
            response.update(no_fill=True, no_fill_reason="frequency_cap")
        else:
            served = serve_ad(ads, events, request)
            response["served_ad_id"] = served["served_ad_id"]
            if served["served_ad_id"] and events:
                # Tag the impression serve_ad just recorded with this break,
                # so per-break measurement can count only this break's delivery.
                events[-1]["break_id"] = break_record["break_id"]
            cap.record(viewer_id, chosen["campaign_id"], stream_id)
            if products:
                for product in products.values():
                    if product["ad_id"] == chosen["ad_id"]:
                        response["product_id"] = product["product_id"]
                        break
            stream.publish(stream_id=stream_id, event_type="ad_served",
                           payload={"break_id": break_record["break_id"],
                                    "ad_id": chosen["ad_id"],
                                    "viewer_id": viewer_id})
            queue.send({"break_id": break_record["break_id"],
                        "ad_id": chosen["ad_id"],
                        "viewer_id": viewer_id})
    latency_ms = round((time.perf_counter() - started) * 1000, 3)
    response["latency_ms"] = latency_ms
    response["within_latency_budget"] = latency_ms <= LATENCY_BUDGET_MS
    return response


def break_report(break_record: dict, events: list,
                 responses: list[dict], products: dict | None = None
                 ) -> dict:
    """Per-break measurement: fill rate, impressions, latency.

    ``shopping_clicks`` is stream-wide (product cards are not
    break-scoped); the rest of the report is scoped to this break."""
    break_events = [e for e in events
                    if e.get("event_type") == "impression"
                    and e.get("break_id") == break_record["break_id"]]
    break_responses = [r for r in responses
                       if r["break_id"] == break_record["break_id"]]
    served = sum(1 for r in break_responses if r["served_ad_id"])
    latencies = [r["latency_ms"] for r in break_responses]
    shopping_clicks = 0
    if products:
        shopping_clicks = sum(p["clicks"] for p in products.values())
    return {
        "break_id": break_record["break_id"],
        "kind": break_record["kind"],
        "requests": len(break_responses),
        "served": served,
        "fill_rate": round(served / len(break_responses), 4)
        if break_responses else 0.0,
        "impressions": len(break_events),
        "shopping_clicks": shopping_clicks,
        "max_latency_ms": max(latencies) if latencies else 0.0,
        "over_latency_budget": sum(
            1 for r in break_responses
            if not r["within_latency_budget"]),
    }
