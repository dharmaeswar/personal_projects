# Audience Identity Resolution Service

A portfolio project for a FreeWheel-style ad-platform software
engineering role: the identity layer that lets an ad platform recognise
one person across a TV, a phone, and a laptop, build audiences from
that graph, and answer targeting lookups fast.

**All data is synthetic and seeded.** No real person, device,
advertiser, or company data is used, and nothing here describes a real
FreeWheel or Comcast system.

## Problem statement

An ad platform sees identifiers, not people: a connected-TV device ID
here, a mobile advertising ID there, a cookie somewhere else. Targeting,
frequency management, and measurement all need those fragments resolved
into identities — deterministically, with data-quality guardrails, and
with lookups cheap enough to sit near an ad-serving path.

## What it does

- **Identity graph** (`identity_service/graph.py`) — a union-find over
  `type:value` identifiers (device, cookie, mobile ad ID, hashed email,
  household). Linking is transitive and idempotent; the canonical
  cluster ID is the smallest member, so cluster IDs are stable no
  matter what order links arrive in.
- **Validated ingest** (`identity_service/ingest.py`) — every event is
  schema-checked (timestamp, identifier types, channel, event type).
  Bad rows are quarantined with the exact failure reason, never dropped
  silently, and a batch whose quarantine rate crosses a threshold is
  flagged in the ingest report.
- **Profiles** (`identity_service/profiles.py`) — per-cluster
  aggregates: event counts by type, channels, identifier types, and
  first/last seen. Segment rules read profiles, never raw events.
- **Segment evaluation** (`identity_service/segments.py`) — named rules
  (`all` / `any` combinators; `==`, `!=`, `>=`, `<=`, `>`, `<`, `in`,
  `contains`) over profile fields. Unknown fields or operators fail at
  definition time instead of silently matching nobody.
- **JSON API** (`identity_service/api.py`) — standard-library HTTP
  service: `POST /events`, `GET /identities/{type}/{value}`,
  `POST /segments/evaluate`, `GET /metrics`, `GET /health`. The service
  rebuilds the graph from accepted events after each batch, which keeps
  cross-batch cluster merges correct by construction.
- **Metrics** (`identity_service/metrics.py`) — counters plus
  p50/p95/p99 latency summaries for ingest, lookup, and segment
  evaluation, so a slow lookup is visible before it becomes a timeout.

## Added for the PDI Technologies Data Analyst (Mid-Level) role (Dec 4, 2026)

The BI-team half of the work: a segment is only useful once it leaves the
platform as a file the CRM team can load.

- **Audience export** (`identity_service/audience_export.py`) — one
  transfer row per identity matching a segment, keyed on the hashed email
  when the identity has one (otherwise the stable cluster ID); raw device
  IDs and cookies never leave the platform in the file. Rows carry the
  channels the identity was seen on (so the CRM team can pick email / SMS
  / push), activity volume, and first/last seen for recency. Validation
  quarantines bad rows with a reason — no cluster ID, no channel, a
  non-positive event count, or a duplicate cluster ID that would
  double-send a campaign — instead of silently dropping them. Output is a
  fixed-header CSV plus a reconciliation manifest (segment, destination,
  valid/quarantined counts, quarantine reasons, per-channel counts,
  distinct contact keys) for the receiving team. Demo run: the
  `ctv_heavy` segment exports 2 valid rows, 0 quarantined, channels
  ctv 2 / desktop 1 / mobile 1.

## Run it

```bash
python run_demo.py            # synthetic cross-device scenario
python -m identity_service.api  # (or import serve() and run the server)
pytest                        # full test suite (40 tests, all passing)
```

## Design notes and limits

- Standard library only at runtime; `pytest` is the sole dev
  dependency. That is a deliberate choice for a portfolio build: every
  behaviour is visible in this repo, nothing hides inside a framework.
- Rebuild-after-ingest is O(total events) per batch. A production
  identity graph would apply links incrementally and persist to a
  low-latency store (the JD names Aerospike/Kafka/Snowflake); the
  rebuild keeps this model's merge semantics provably correct, and the
  trade-off is stated rather than hidden.
- Matching is deterministic and exact (shared identifier = same
  identity). Probabilistic/device-graph matching is out of scope.
