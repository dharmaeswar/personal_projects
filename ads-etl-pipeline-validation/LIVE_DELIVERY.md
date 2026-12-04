# Live-stream ad delivery

Added Dec 4, 2026 for the Twitch Software Engineer I, Ads role
(Greenhouse 8971865002). The posting owns the systems behind
real-time ad delivery, ad measurement and live shopping on live
streams: design, build and operate services that deliver ads to
millions of viewers, handle the biggest live events, and launch new
ad formats, placements and measurement features. This module models
that delivery path in the same plain-Python style as the rest of the
project, on top of the ad-serving core (`ads_etl/ad_serving.py`).

## What it does

- **Ad breaks** (`schedule_break`, `breaks_for_stream`) — pre-roll /
  mid-roll / post-roll breaks on a stream timeline. Overlapping
  breaks on the same stream, duplicate ids, unknown kinds and
  non-positive durations are rejected before anything is stored.
- **Pacing** (`PacingTracker`) — a campaign's daily budget is spread
  evenly across the live event window: spend must stay at or below
  `budget * elapsed_fraction` plus a 10% tolerance, so a campaign
  cannot burn its whole budget in the first minutes of a big stream.
- **Frequency capping** (`FrequencyCap`) — per viewer, per campaign,
  per stream: a viewer sees a campaign at most 3 times per stream
  by default.
- **Event stream, Kinesis-shaped** (`EventStream`) — append-only
  ordered log with sequence numbers and shard key = stream id;
  consumers read from a sequence number and replay exactly the
  records after it.
- **Delivery queue, SQS-shaped** (`DeliveryQueue`) — FIFO queue with
  a visibility timeout: a received message is hidden until deleted
  or its timeout lapses, when it becomes visible again; after 3
  failed receives it moves to the dead-letter queue.
- **Ad store, DynamoDB-shaped** (`AdStore`) — key-value store with
  conditional writes (`put_if_absent`, version-checked update) and
  TTL expiry for cached ad decisions.
- **Live shopping** (`attach_product`, `record_product_click`) — a
  shoppable product card linked to a served ad, with click counts.
- **Serving** (`serve_live_ad`) — one break's delivery decision end
  to end: picks the best eligible ad, enforces pacing and the
  frequency cap, attaches a live-shopping product card when one
  exists, publishes the delivery event to the stream and the queue.
  A decision blocked by pacing or the cap returns `no_fill` with the
  reason and records no impression. Decision latency is measured
  against a 100 ms budget and reported, not hidden.
- **Measurement** (`break_report`) — per break: requests, served,
  fill rate, impressions, max latency, decisions over the latency
  budget. Shopping clicks are stream-wide (product cards are not
  break-scoped).

## Run

```bash
python -m pytest tests/test_live_delivery.py -q   # 22 passed
python -m pytest tests/ -q                        # 107 passed
```

## Honest limits

In-memory model, standard library only — not a production ad server.
There is no Go, TypeScript/React, or real AWS here: those are JD
skills Dharma has not used, so they are NOT claimed on the resume
and stay flagged as gaps in the application package's NOTES.md. The
Kinesis / SQS / DynamoDB shapes are local simulations of the
produce / consume / conditional-write patterns, and the latency
numbers are measured on this machine, not on Twitch's fleet.
