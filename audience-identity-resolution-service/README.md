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

## Added for the IQVIA Senior Software Engineer (React) role (Dec 5, 2026)

Throtle (an IQVIA company) builds the identity layer for healthcare
marketing: resolve identifiers into people, build audiences, serve
lookups fast. This project already was that layer; the additions are
the two halves the posting names that it lacked — a React frontend and
a PostgreSQL-modeled store, plus the AWS deploy shape.

- **React dashboard** (`frontend/`, React 18 + Vite) — identity
  lookup by type/value with the cluster and profile shown;
  cluster table (most events first); segment builder with the
  `ctv_heavy` / `cross_device` presets evaluated live against
  `POST /segments/evaluate`; quarantine table with the exact failure
  reason per row; metrics panel with counters and p50/p95 latencies.
  A failed load shows the error instead of an empty dashboard. The
  dev server proxies API paths to the Python service on `:8080`.
- **PostgreSQL-modeled persistence**
  (`identity_service/storage.py`) — the production DDL
  (`POSTGRES_DDL`: `identity_events`, `identity_clusters`,
  `identity_links`, `audience_exports`, JSONB/TIMESTAMPTZ) plus a
  `SqliteIdentityStore` implementing the same tables and queries
  against SQLite for local runs and tests; the dialect differences
  are documented in the module, not hidden. Identifier lookup is one
  indexed query on `identity_links`.
- **Dashboard API** (`identity_service/api.py`) — `GET /clusters`
  (every cluster with its profile, most events first) and
  `GET /quarantine` (quarantined rows with reasons, newest first,
  capped at 500). Ingest now keeps quarantined rows instead of
  reporting and forgetting them.
- **AWS deploy notes** (`deploy/aws.md`, `deploy/terraform/main.tf`)
  — ECS Fargate behind an ALB, RDS Postgres, S3 export bucket with a
  Lambda notify, API Gateway throttling, and OWASP notes. The
  Terraform is a skeleton; nothing has been deployed to AWS.
- Tests: 46 pytest tests (6 new: storage round-trip, export record,
  DDL tables, cluster ordering, quarantine retention, HTTP endpoints)
  and 4 Vitest tests for the dashboard.

## Added for the GEICO Senior Marketing Data Ops Engineer II role (Dec 8, 2026)

GEICO's Independent Agent organization runs a messaging automation
platform for customer email and SMS across sales, service, and claims
journeys, and needs the instrumentation and event pipelines that feed
campaign and journey triggers — especially where the data does not exist
yet. This project already resolved audiences; the addition is the
trigger feed that turns audience membership into journey events.

- **Journey-trigger feed** (`identity_service/trigger_feed.py`) — each
  batch diffs per-segment membership against the previous snapshot and
  emits `audience_entered` / `audience_exited` trigger events (contact
  key, channels, event volume, first/last seen) as a JSONL feed a CRM /
  marketing-automation loader can read. Event IDs are deterministic
  hashes of trigger type + segment + cluster, so a re-run of the same
  batch never double-fires a journey. Triggers with no channel, no
  events, a missing profile, or a duplicate in the batch are
  quarantined with a reason, never emitted silently, and every batch
  ends with a manifest (entered / exited / quarantined per segment).
- Tests: 6 new pytest tests (entered, second-batch-only entrant, exit,
  missing-profile quarantine, deterministic event IDs, JSONL round-trip).

## Added for the T-Mobile T-Ads Senior Software Engineer, Platform role (Dec 8, 2026)

T-Ads needs a Senior Software Engineer on its Platform team to design,
implement, and deploy scalable software, cloud, and identity solutions
— microservices, public cloud, CI/CD, and infrastructure as code, with
tests driving quality deliverables. This project already was the
identity layer for an ad platform with a JSON-API microservice and AWS /
Terraform deploy notes; the addition is the CI/CD gate the posting
names that it lacked.

- **CI gate** (`scripts/ci_gate.py`) — the one command a pipeline step
  runs before a deploy, standard library only. Three gates, one
  PASS/FAIL line each, exit 0 only when all pass: (1) unit tests —
  runs the full pytest suite and requires a clean `N passed` summary;
  (2) API smoke — boots the real service on an ephemeral port and
  proves `GET /health` answers `{"status": "ok"}`, `POST /events`
  ingests a 2-event cross-device batch, `GET /identities/maid/m-900`
  resolves the merged cluster, and `GET /metrics` returns live
  counters; (3) demo — `run_demo.py` exits 0. A failing gate fails
  the build instead of shipping a broken service.
- Tests: 9 new pytest tests (pytest-summary parsing incl. failure and
  error lines, endpoint probe pass/fail/unreachable against a local
  throwaway server, gate-summary exit codes). Full suite: 61 tests,
  all passing; `python scripts/ci_gate.py` reports CI GATE: PASS (3/3
  gates).

## Added for the Experian Software Engineer II role (Dec 13, 2026)

Experian is a consumer-data and technology company; this project
already resolved fragmented identifiers into identities with validated
ingest. The addition is the consumer-facing half such a platform
needs: what happens when a consumer says a record about them is wrong.

- **Consumer dispute workflow** (`identity_service/consumer_disputes.py`)
  — open a dispute against a specific field (account, balance, status,
  address, name, inquiry) with a fixed reason-code list (`not_mine`,
  `wrong_balance`, `wrong_status`, `duplicate_record`,
  `outdated_information`, `identity_mismatch`); unknown fields or
  reason codes fail loudly with the exact reason. Submission is
  idempotent on a caller-supplied key, so a retried request never opens
  a second dispute. Status moves through a small state machine
  (open -> investigating -> resolved / rejected) with illegal moves
  rejected, every transition appends an audit event, consumer
  references are masked in all output, and a 30-day investigation
  window drives overdue flags plus a by-status / by-reason summary
  report. Honest scope: a synthetic, standard-library Python model of
  a dispute component — no real consumer or bureau data, no Experian
  affiliation, and the window is a modelling choice, not legal advice.
- Tests: 8 new pytest tests (due date + masking, idempotent retry,
  loud validation, full lifecycle, illegal transitions, overdue rules,
  summary counts, unknown dispute). Full suite: 69 tests, all passing.

## Run it

```bash
python run_demo.py            # synthetic cross-device scenario
python -m identity_service.api  # API on http://127.0.0.1:8080
pytest                        # full test suite (69 tests, all passing)
cd frontend && npm install && npm test   # 4 frontend tests, all passing
npm run dev                   # Vite dev server on :5173, proxies API to :8080
npm run build                 # production build into frontend/dist/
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
