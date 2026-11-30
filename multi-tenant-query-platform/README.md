# Multi-Tenant Query Platform

A portfolio project for the **Box — Senior Software Engineer, Query Platform** application (job 8393885, Redwood City, CA). It models the platform layer behind Box's Query Platform idea: many tenants define their own schemas and query their data in real time — the foundation for custom applications, dashboards, real-time analytics, and search/AI experiences.

**All data is synthetic.** No real Box data, customers, or documents are used, and nothing here describes a real Box system. There is no live Kubernetes cluster, BigTable, Elasticsearch, or Spark: the index, store, and query engine are plain Python so the platform logic can be tested end to end.

## Problem statement

When one platform serves many tenants, the platform team has to solve problems no single tenant sees:

- **Tenant-defined schemas** — each tenant defines its own fields and types; schemas are versioned so old documents stay valid when a schema changes.
- **Real-time query** — filters, full-text search, sorting, pagination, and aggregations over the matched set, answered from an inverted index rather than a full scan.
- **Tenant isolation** — one tenant's schemas, documents, and index terms must never leak into another tenant's results.
- **Safe ingest** — streaming ingest retries (Kafka/PubSub at-least-once delivery) must not duplicate documents, so ingest is idempotent on document id.
- **Operability** — per-operation latency and error counters so on-call can see slow queries and ingest failures without digging through logs.

## Update — Notion, Software Engineer, Collections Infra (Nov 30, 2026)

This project was extended for the **Notion — Software Engineer, Collections
Infra** application (Ashby job 0fb1f7e2-ffe4-433c-a27d-62fa7f1d880f). The
Collections Infra team scales the infrastructure behind Notion's database
block: database load performance, P95 latency at scale, microservices,
high-volume writes, concurrency, and a platform other teams build on. The
original Box query-platform core already models the database-block shape
(tenant-defined schemas = a database's custom properties, real-time query,
tenant isolation), so it was extended rather than rebuilt:

- **High-volume write path** (`query_platform/writes.py`) — batched writes
  with backpressure (bounded queue; full queue REJECTS and counts, never
  silently drops), idempotent apply keyed on content hash, optimistic
  concurrency (per-row versions; a stale expected version is a counted
  conflict and the row is left alone), and a write-ahead log with replay
  for recovery.
- **P50/P95 measurement** (`query_platform/perf.py`) — a latency recorder
  with nearest-rank P50/P95/max per operation, and a concurrent load
  harness driving mixed read/write load across worker threads, reporting
  throughput, tail latency, and errors.
- **Service boundaries** (`query_platform/boundaries.py`) — the core split
  into a WriteService (the ONLY writer: schemas + ingest) and a
  ReadService (queries and health only; no write method exists on it),
  sharing one core so reads see writes immediately.
- **Perf demo** (`run_perf.py`) — seeds a Notion-style database collection
  (2,000 rows), runs 800 mixed operations across 8 workers, and prints
  P50/P95. Seeded run Nov 30, 2026: 2,000 rows applied, 0 duplicates,
  0 conflicts; 800 ops in 0.57s (1,401 ops/s), 0 errors; query P50
  1.216ms / P95 29.053ms, write P50 0.056ms / P95 20.490ms — local-model
  numbers from this in-memory platform, not production benchmarks.

## What is inside

```
query_platform/
  schemas.py    Versioned tenant schemas (FieldDef, SchemaVersion, SchemaRegistry)
  store.py      Document store: idempotent insert/upsert, JSON snapshot round-trip
  index.py      Inverted index for full-text search + exact-match field indexes
  query.py      Query engine: filters ($eq/$ne/$gt/$gte/$lt/$lte/$in), search, sort,
                pagination, aggregations (count, sum, avg, group-by)
  service.py    Tenant-scoped service API + latency/error observability
  writes.py     Batched write path: backpressure, idempotency, optimistic
                concurrency, write-ahead log with replay
  perf.py       Latency recorder (P50/P95/max) + concurrent load harness
  boundaries.py WriteService (only writer) / ReadService (read-only) split
run_demo.py     End-to-end demo: two tenants, schemas, ingest, queries, aggregations
run_perf.py     Collections Infra perf demo: seed 2,000 rows, 800-op mixed load
tests/          Pytest suite covering every module
```

## Run it

```bash
python3 run_demo.py
python3 run_perf.py
python3 -m pytest -q
```

## Example

```python
from query_platform import FieldDef, QueryPlatformService

svc = QueryPlatformService()
svc.define_schema("acme", "contracts", [
    FieldDef("title", "string", required=True),
    FieldDef("status", "string", required=True),
    FieldDef("amount", "number", required=True),
])
svc.ingest("acme", "contracts", "c1",
           {"title": "Master services agreement renewal",
            "status": "approved", "amount": 120000})
svc.query("acme", "contracts", {
    "search": "renewal",
    "filter": {"status": "approved", "amount": {"$gte": 50000}},
    "sort": [("amount", "desc")],
    "aggregate": {"count": True, "sum": {"total_amount": "amount"}},
})
```

## Honest limits

- In-memory store and index (JSON snapshot only); no BigTable/Elasticsearch/Spark, no Kubernetes, no Istio — the deployment and scaling layers the real role operates are modeled as module boundaries, not run here.
- Single-process, single-node: no sharding, replication, or distributed consistency; the "distributed systems" work is the idempotent-ingest and versioning design, not a cluster.
- Search is token AND over lowercased alphanumeric terms; no ranking, stemming, or fuzzy matching.
- Demonstrated on a handful of seeded documents, not at production scale.
