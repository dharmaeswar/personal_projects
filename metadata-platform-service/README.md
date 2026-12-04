# Metadata Platform Service

A portfolio project for the **Box — Software Engineer III, Metadata
Platform** application (Greenhouse job 8351020, Redwood City, CA). It
models the platform layer behind Box's Metadata Platform idea: customers
attach structured metadata to files so content becomes discoverable,
annotated, secured, and retained — and internal products (Shield,
Extract, Relay, Sign, Governance) build on the same platform.

**All data is synthetic and seeded in code.** No real Box data, customers,
or files are used, and nothing here describes a real Box system. There is
no live Kubernetes cluster, BigTable, Istio, Kafka, or PubSub: the store,
index, and event log are plain Python so the platform logic can be tested
end to end.

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, Databricks, Kafka
(Spring Boot + Kafka event pipelines built at AMDOCS), Docker, Kubernetes,
EKS, Terraform, Jenkins, GitLab CI/CD, PyTest. This project does **not**
claim production BigTable, Istio, PubSub, or GCP operation — those parts
are modeled as module boundaries and named as honest limits below.

## Problem statement

A metadata platform has to solve problems no single file sees:

- **Templates** — customers define their own metadata schemas; schemas
  are versioned so old metadata stays valid when a template changes.
- **Validation** — metadata that fails its template (wrong type, missing
  required field, bad enum value) must never be stored.
- **Discovery** — content is found by what its metadata says, with
  faceted search by template, owner, and field value.
- **Lineage** — an extract job reads a contract and a report derives from
  it; when a file changes, the platform must say what breaks.
- **Streaming events** — producers publish metadata change events with
  at-least-once delivery, so redelivery must not double-apply.
- **Operability** — per-operation latency and error counters and a health
  snapshot so on-call can see failures without digging through logs.

## What it does

- **Versioned templates** (`metadata_platform/schemas.py`) — field defs
  (string, number, boolean, date, enum) with required flags; each
  redefinition creates a new version; old versions stay addressable and
  can be deprecated.
- **Validated catalog** (`metadata_platform/catalog.py`) — metadata
  instances attached to objects; every apply is validated against its
  template version, re-applying creates a new instance version with full
  history, and deprecated versions refuse new applies.
- **Lineage graph** (`metadata_platform/lineage.py`) — nodes (file, job,
  dataset) and derived-from edges; cycle-safe; upstream/downstream walks
  with a depth limit for change-impact analysis.
- **Streaming event log** (`metadata_platform/events.py`) — Kafka/PubSub
  shape: at-least-once delivery, deduplication on event id, per-entity
  ordering, ordered replay, and a dead-letter list for malformed events.
- **Discovery** (`metadata_platform/search.py`) — token-AND full-text
  search over metadata values plus faceted filters (template, owner,
  field value), stable paginated results; a re-applied template replaces
  the stale index entry so search shows current metadata only.
- **Service boundary** (`metadata_platform/service.py`) — one object owns
  registry, catalog, lineage, events, and index, so one call applies
  metadata, logs the event, and updates the index; every operation
  records latency and error counts, and `health()` exposes them.
- **OpenLineage export** (`metadata_platform/openlineage.py`, added Dec 4,
  2026 for the TD Bank Software Engineer II application, Req R_1521817)
  — every lineage edge rendered as an OpenLineage COMPLETE run event
  (job namespace + name, deterministic run id, input/output datasets)
  so DataHub, OpenMetadata, or Collibra-style consumers can ingest it.
- **Knowledge-graph queries** (`metadata_platform/knowledge_graph.py`,
  added Dec 4, 2026) — one-hop neighbours in both directions, shortest
  path between two nodes, and the transitive downstream impact set for a
  node, over the same cycle-safe lineage graph.
- **REST API** (`metadata_platform/api.py`, added Dec 4, 2026) — stdlib
  `http.server` boundary: health, search, lineage upstream/downstream,
  graph neighbours, and metadata applies, with the router kept pure so
  the whole API is tested without opening a socket.
- **PostgreSQL schema** (`sql/schema.sql`, added Dec 4, 2026) — DDL for
  templates, metadata instances, lineage nodes/edges, events, and
  dead letters, mirroring the in-memory model for a PostgreSQL store.

## Run it

```bash
pip install -r requirements.txt
python3 -m pytest -q
python3 run_demo.py
```

Demo output: 2 templates, 4 metadata applies (3 objects, 1 update),
lineage file -> job -> report, a redelivered event accepted once, search
and upstream/downstream answers, and a health snapshot with 0 errors and
0 dead letters.

## Honest limits

- In-memory store, index, and event log (no persistence beyond the
  process); no BigTable, Elasticsearch, or Spark — the storage and query
  layers the real role operates are modeled as module boundaries. The
  PostgreSQL schema in `sql/` is DDL only: no live database is connected
  and no run against PostgreSQL is claimed.
- The OpenLineage export builds JSON event documents only; nothing sends
  them to a Marquez server or any lineage backend.
- The REST API runs on stdlib `http.server` with no auth, TLS, or rate
  limiting: a demo boundary, not a production service.
- Single-process, single-node: no sharding, replication, or distributed
  consistency; the "distributed systems" work is the idempotent-event
  and versioning design, not a cluster.
- Search is token AND over lowercased alphanumeric terms; no ranking,
  stemming, or fuzzy matching.
- Demonstrated on a handful of seeded objects, not at production scale.
