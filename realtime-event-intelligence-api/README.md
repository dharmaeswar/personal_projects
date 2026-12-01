# Real-Time Event Intelligence API

A Python backend service for a real-time event and threat intelligence
platform: it ingests streaming event signals, scores them for severity,
dedupes repeats, persists them in SQL, and serves alerts over a REST API
guarded by bearer-token auth (OAuth2-style scopes).

Built as a portfolio project for a Software Engineer III, Backend
application (real-time streaming data, microservices, SQL databases,
identity and access management). All event data is synthetic and seeded;
no real events, sources, or alerts are involved, and nothing here
describes a real platform or a real threat posture.

## What it does

- **Stream** (`event_intel/stream.py`) — an in-memory streaming topic
  with partitions, offsets and consumer-group tracking, modelled on a
  Kafka topic: producers publish event signals, consumers read in offset
  order and commit offsets per group.
- **Scoring** (`event_intel/scoring.py`) — a deterministic severity score
  (0–100) from source reliability, keyword severity, corroboration count
  and recency decay. Scores >= 70 raise a critical alert, >= 40 a watch.
- **Dedupe** (`event_intel/store.py`) — every event gets a fingerprint
  from its source id, normalized text and event type; repeats are dropped
  and counted instead of stored twice.
- **Store** (`event_intel/store.py`) — SQLite tables for events and
  alerts, with queries for alerts by minimum severity and by id.
- **Auth** (`event_intel/auth.py`) — bearer tokens with scopes
  (`events:write`, `alerts:read`) and expiry, the way an OAuth2/OIDC
  access token works: expired tokens and wrong scopes are rejected.
- **Windowing** (`event_intel/windowing.py`) — Flink-style tumbling
  windows over event time, with a watermark that closes windows and
  an allowed-lateness bound: events arriving after their window
  closed are counted as late and dropped, never silently merged.
- **Checkpointing** (`event_intel/checkpoint.py`) — signal schema
  validation, a dead-letter queue for malformed records, exactly-once
  handling that skips redelivered records, and offset snapshots so a
  restarted consumer resumes where it stopped instead of replaying
  the whole topic. The pipeline (`event_intel/pipeline.py`) now
  validates every record, routes bad ones to the DLQ, and buckets
  scored events into tumbling windows.
- **API** (`event_intel/api.py`) — a small HTTP service (stdlib only):
  `POST /v1/events` ingests one signal, `GET /v1/alerts` lists alerts,
  `GET /v1/alerts/{id}` fetches one, `GET /health` is the liveness check,
  `GET /metrics` serves Prometheus-style metrics text (no auth, internal scrape).

## Streaming at scale (new, Nov 2026 — for the Zscaler Senior SDE, Data & APIs application)

- **Anomaly detection** (`event_intel/anomaly.py`) — statistical and
  rules-based detectors over windowed telemetry counts: z-score against
  a rolling baseline, a median/MAD detector robust to spikes already in
  the baseline, and rules (absolute ceiling, rate-of-change). Detectors
  wait for at least 5 history points before flagging, so a 2-point
  baseline cannot produce a false spike. Anomalies from different
  sources in the same window are correlated into one signal.
- **Backpressure & cost** (`event_intel/backpressure.py`) — bottleneck
  triangulation across producer / broker / consumer / stateful-operator
  stages (lowest drain ratio wins, ties break on queue depth); a
  backpressure controller that recommends scale-consumers, tune-consumer
  or shed-load with the reason attached; and a planning cost model for
  cost per TB/day (ingest / retention / scan split).
- **Versioned APIs** (`event_intel/apiversion.py`) — API contracts with
  additive-only evolution checks (removals and type changes are named
  violations), version negotiation (highest supported at or below the
  requested version), and a deprecation registry with removal versions.

```bash
python run_scale_demo.py   # detectors + correlation + bottleneck + backpressure + API compat
```

Demo results: 4 anomalies found across the detectors; 1 correlated
signal (two sources spiking in window 10, critical); bottleneck is the
consumer (drain ratio 0.53, 98% utilized, queue 45,000); backpressure
recommends scaling consumers; v1 → v2 is backward compatible
(additive `severity` field); 10 TB/day costs $1,060/day with retention
dominating. Cost constants are illustrative planning numbers, not
measured cloud prices, and the detectors are statistical/rules-based
stand-ins — no production ML model is claimed.

## Batch pipelines & API-first contracts (new, Nov 2026 — for the Zscaler SDE, Data & APIs junior application)

- **Batch pipeline** (`event_intel/batch.py`) — the Spark-style batch counterpart to the streaming windows: per-source, per-hour rollups over stored telemetry (event count, mean/max severity, alert count, critical count) with a SQL GROUP BY over the events table, plus a backfill that recomputes a time window. Rollups are keyed by (source_id, hour_start), so re-running a backfill replaces rows instead of double counting.
- **gRPC contract** (`event_intel/telemetry.proto`) — `TelemetryService` with `IngestEvent`, `ListAlerts`, `GetAlert`, and server-streaming `StreamEvents`, mirroring the REST surface. It is the contract only: no gRPC server is implemented (the service runs on the stdlib HTTP server), so a code generator would produce the server stubs from this definition.
- **OpenAPI contract** (`openapi.yaml`) — OpenAPI 3 contract for the whole REST API (health, ingest, list/get alerts) with the bearer-token scopes, matching the implemented endpoints.
- **Tests** (`tests/test_batch.py`) — 8 tests: grouping by source/hour, window bounds (start inclusive, end exclusive), idempotent backfill, empty and reversed windows, upsert replacement, source filtering.

```bash
python run_batch_demo.py   # backfill + rollups over two seeded hours
```

Demo results: 6 seeded events across 2 sources and 2 hours produce 4 rollups; re-running the backfill writes the same 4 rows (no double counting); edge-1 hour 1 has 3 events, mean severity 54.7, max 82, 2 alerts, 1 critical.

## Observability & on-call (new, Dec 2026 — for the Zscaler SDE, Data & APIs junior application)

- **Metrics** (`event_intel/observability.py`) — the operating layer for the service: per-endpoint request counts, error rates and p50/p95/max latency (samples capped at the latest 1,000 per endpoint), consumer-lag tracking, event-ingested and DLQ counters, all recorded under one lock so the threaded HTTP server can record safely.
- **Scrape endpoint** (`GET /metrics` in `event_intel/api.py`) — every request is timed and counted, then exposed as Prometheus-style text (`event_intel_http_requests_total`, `event_intel_http_latency_p95_ms`, `event_intel_consumer_lag_ms`, and the ingest/DLQ counters). No auth, like `/health`: it is an internal scrape endpoint, not a customer API.
- **Incident summary** — `Metrics.incident_summary()` turns the numbers into one plain-language triage paragraph: total requests, the endpoint with the highest error rate, the slowest endpoint by p95, and current consumer lag, so an on-call responder starts from the worst problem instead of raw counters.
- **Tests** (`tests/test_observability.py`) — 10 tests: percentile math, error-rate and latency math, lag/counter tracking, Prometheus text shape, incident-summary wording, lossless recording from 4 threads (1,000 requests), and the live `/metrics` endpoint (counts reflect real requests, no auth required).

## Honest limits

All event data is synthetic and seeded; nothing describes real Zscaler telemetry, customers, or threats. The detectors are statistical/rules-based stand-ins — no production ML model is claimed. The cost constants are illustrative planning numbers, not measured cloud prices. The stream is in-memory and single-process, not Kafka/Spark/Flink at TB+/day scale; the gRPC service is a .proto contract, not a running server; there is no Azure/GCP deployment and no Kubernetes setup. Metrics live in process memory and reset on restart — there is no metrics persistence, alerting rule, or dashboard. The AI-SDLC fluency in the JD is a workflow claim, not something this codebase proves.

## Run it

```bash
pip install -r requirements.txt   # pytest only; the service is stdlib-only
python run_service.py             # seeds a stream, runs the consumer, serves on :8000
```

Then, with a token minted by the service log (or any `alerts:read` token
from `event_intel.auth.mint_token`):

```bash
curl http://127.0.0.1:8000/health
curl -H "Authorization: Bearer <token>" http://127.0.0.1:8000/v1/alerts?min_severity=70
curl -X POST -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
  -d '{"source_id":"wire-1","event_type":"outage","text":"power outage downtown","reliability":0.9,"corroborations":3}' \
  http://127.0.0.1:8000/v1/events
```

## Tests

```bash
python -m pytest tests/ -q
```

77 tests cover the stream offsets, the scoring bands and decay, dedupe
counts, the SQL store, token expiry and scopes, and the API endpoints
(including unauthenticated and wrong-scope rejections), plus the new
anomaly detectors, backpressure/cost model, API versioning, the
batch rollups/backfill, and the observability metrics (95 tests total).
