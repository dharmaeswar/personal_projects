# External System Data Connectors

A Python connector framework that mirrors the work of Palantir's Connectivity
team: first-class software connectors that integrate external systems —
databases, enterprise applications, cloud storage, web services, and
streaming systems — into a data platform, plus the shared infrastructure
behind them (SDK, registry, build/distribution, security, observability).

Built for the Palantir **Backend Software Engineer — Data Connectors**
(New York, hybrid) application, Nov 30, 2026.

## What it does

- **Connector SDK** (`connectors/sdk.py`) — a typed base class every
  connector implements: config validation, connect / read / writeback /
  disconnect lifecycle, and a shared error taxonomy. Kinds: database,
  enterprise app, cloud storage, web service, streaming.
- **Registry** (`connectors/registry.py`) — versioned connector registry
  with semantic-version compatibility checks, deprecation and retirement,
  and a monorepo-style distribution manifest (artifact path + checksum).
- **Ingest** (`connectors/ingest.py`) — batch import with dedupe, CDC
  (Debezium-style change events: insert / update / delete with
  before/after images and LSN ordering), interactive-query pushdown, and
  idempotent writeback.
- **Streaming** (`connectors/streaming.py`) — Kafka/Flink-style topic:
  keyed partitions, per-partition offsets, consumer groups with
  at-least-once redelivery and a dead-letter queue after 3 failed
  deliveries, event-time watermarks with allowed lateness.
- **Sink** (`connectors/sink.py`) — Iceberg-style partitioned table:
  schema evolution (add column), partition pruning on read, snapshot
  history.
- **Security** (`connectors/security.py`) — credential vault with
  redacted logging, per-connector scopes, and an audit trail.
- **Observability** (`connectors/observability.py`) — counters, latency
  samples (mean / p95), health checks, error classification
  (transient / permanent / config), and a run report.
- **Build** (`connectors/build.py`) — Gradle-style multi-project build
  graph with topological ordering, cycle detection, a custom-plugin
  concept, content-hash build cache, and packaging manifests.

## Run

```bash
python -m pytest tests/ -q
python run_demo.py
```

## Honest limits

Python standard library only. No Kafka broker, Flink cluster, Debezium,
Iceberg catalog, Gradle, or live external system is called: each module
names the real service it mirrors and models its behaviour in memory.
The demo data is seeded and deterministic. The resume does NOT claim
production Kafka, Flink, Debezium, Iceberg, Gradle, or Palantir Foundry
experience — those depths are project-level, and the gaps stay flagged
in the application package NOTES.md.

## Update Dec 17, 2026 — Connectivity Platform and Product

Added for the Palantir **Software Engineer, Connectivity Platform and
Product** role (Lever 3fad64c5-8560-483b-a73e-c34dec2fda7b, New York):

- **Connectivity diagnostics** (`connectors/connectivity.py`) — the checks
  run before a connector talks to a customer system: HTTPS-only endpoint
  validation, network-access host allowlist, TLS trust (certificate
  hostname, trusted issuer, expiry — never bypassed), proxy routing
  validation, and least-privilege auth-scope checks. All failures are
  reported at once with a plain remediation hint, runtime errors are
  classified (tls / proxy / auth / network / dns) with a next step, and
  transient retries use capped exponential backoff.
- 11 tests in `tests/test_connectivity.py`, all passing
  (`python -m pytest tests/test_connectivity.py -q`).

Honest limits unchanged: synthetic in-memory modelling only. No network
call, real certificate, proxy, or credential is used, and this is not a
claim of production TLS/network-security or React/frontend experience.
