# Telecom Order Management Microservice

A Spring Boot 3 REST microservice for a business order-management platform,
built as a role project for the T-Mobile Sr Engineer, Software role
(REQ374458, Frisco TX, Dec 4, 2026). It covers the JD's core stack — Java 17,
Spring Boot, REST APIs, microservices, distributed-systems resiliency,
performance measurement, Git, CI/CD (GitHub Actions), JUnit 5 — and the
practices the posting names: workflow orchestration, caching, defect triage
and root-cause analysis, AI-assisted engineering.

All data is synthetic demo data. There is no T-Mobile affiliation, no real
customer data, and no production system behind this service.

## What it does

An order moves through a named-step workflow (VALIDATE → RESERVE → PROVISION
→ CONFIRM), the same step contract a Conductor-style orchestrator runs; the
steps are defined in `service/OrderService.runWorkflow`.

- **Create an order** (`POST /api/orders`, optional `X-Idempotency-Key`):
  replaying a key returns the original order instead of creating a second one.
- **Process** (`POST /api/orders/{id}/process`): runs the workflow. Validation
  failures fail fast (retrying bad input never helps); the PROVISION step
  retries up to 3 times with exponential backoff, then fails with a classified
  incident. A FAILED order can be retried once the downstream recovers.
- **Cancel** (`POST /api/orders/{id}/cancel`): only from CREATED or FAILED.
- **List** (`GET /api/orders?page=0&size=20`): newest first, size 1–100.

## Resiliency

- **Retry** — the PROVISION step retries timeouts and 5xx failures 3 times
  with exponential backoff (100ms, 200ms, 400ms).
- **Circuit breaker** (`service/CircuitBreaker`): opens after 3 consecutive
  provisioning failures; while open, orders fail fast with a `CIRCUIT_OPEN`
  incident instead of hammering a sick downstream; half-opens after the
  cooldown and closes on one successful probe.
- **TTL plan cache** (`service/CatalogCache`): plan lookups go through a
  time-to-live cache with hit/miss counters (`GET /ops/cache`), shaped like
  the Redis cache the JD names. The store is in-memory; swapping it for a
  Redis client keeps the same interface, and no Redis deployment is claimed.

## Defect triage

Every failed order writes an incident (`service/TriageService`) with a
classified root cause — `VALIDATION`, `DOWNSTREAM_TIMEOUT`, `DOWNSTREAM_5XX`,
`DUPLICATE`, `CIRCUIT_OPEN` — and a severity (downstream 5xx / circuit-open
is P1, timeout P2, validation P3). `GET /api/triage` lists the open queue P1
first, then oldest first; `GET /api/triage/patterns` counts open incidents by
failure type so recurring defects surface; `POST /api/triage/{id}/resolve`
records the fix. `GET /api/orders/{id}/incidents` replays one order's failures
in time order — the root-cause view for a production issue.

## Performance

`GET /ops/metrics/latency` reports per-operation p50/p95/max from the
in-memory latency recorder (`service/LatencyRecorder`); order listing is
paginated. Pair it with the `api-performance-testing-framework` project to
load-test this service against an SLA.

## API

| Method | Endpoint | Result |
|---|---|---|
| POST | `/api/orders` | 201 + order (`CREATED`) |
| POST | `/api/orders/{id}/process` | order (`FULFILLED` / `FAILED`) |
| POST | `/api/orders/{id}/cancel` | order (`CANCELLED`), or 409 |
| GET | `/api/orders/{id}` | order, or 404 |
| GET | `/api/orders?page=0&size=20` | `{content, page, size, totalElements, totalPages}` |
| GET | `/api/triage` | open incidents, P1 first |
| GET | `/api/orders/{id}/incidents` | one order's incidents in time order |
| POST | `/api/triage/{id}/resolve` | incident with resolution note |
| GET | `/api/triage/patterns` | open incident counts by failure type |
| GET | `/ops/health` | `{status: UP, circuitBreaker: CLOSED}` |
| GET | `/ops/cache` | cache hits, misses, hit ratio |
| GET | `/ops/metrics/latency` | p50/p95/max per operation |

Error responses share one shape: `{"status","error","details","timestamp"}`.

## Run it

```bash
./run_tests.sh        # builds and runs the full test suite
mvn spring-boot:run   # starts the service on http://localhost:8080
```

Requires Java 17+ and Maven 3.9+.

Example:

```bash
curl -X POST localhost:8080/api/orders \
  -H 'Content-Type: application/json' -H 'X-Idempotency-Key: demo-1' \
  -d '{"customerId":"CUST-1","lines":[{"planCode":"BIZ-UNLTD","quantity":5,"unitPrice":45.00}]}'
curl -X POST localhost:8080/api/orders/<id>/process
curl localhost:8080/api/triage
```

## Tests

`mvn test` — 32 tests, all passing:

- `OrderServiceTest` (12 tests): happy-path fulfilment and totals, idempotent
  replay, validation failures (unknown / retired plan) with P3 incidents,
  provisioning retry-then-success, retry exhaustion with a P1 incident,
  circuit-breaker fail-fast, retry of a failed order after recovery, cancel
  rules, pagination, unknown-order handling.
- `CatalogCacheTest` (4 tests): miss-then-hit, unknown plans never cached,
  TTL expiry, evict forcing a reload.
- `CircuitBreakerTest` (4 tests): opens at the threshold, success resets the
  count, half-open after cooldown then closes, failure in half-open reopens.
- `TriageServiceTest` (5 tests): severity by failure type, P1-first queue
  order, resolve with note, recurring-defect counts, per-order replay order.
- `OrderControllerTest` (7 tests, MockMvc): create → process → get flow,
  idempotent replay over HTTP, 404 unknown order, 400 validation errors,
  409 cancel of a fulfilled order, 400 invalid page size, ops endpoints.

## CI / quality

- `.github/workflows/ci.yml` — GitHub Actions: Java 17, `mvn -B test`, on every
  push and pull request.

## AI-assisted engineering

This project was built with AI-assisted engineering tools (Muse): the
workflow, retry and triage design was specified in prompts, the scaffolding
and tests were generated against that spec, and every test was run and fixed
until green — the same review loop the JD's AI-assisted-engineering
preference describes. No generated code was accepted untested.

## Honest limits

- Storage is in-memory: orders, incidents and metrics reset on restart. No
  database, JPA persistence, Kafka, Redis, or Conductor deployment is claimed;
  the workflow steps, cache and breaker model those contracts in-process.
- The provisioning client is simulated: it models timeout / 5xx failures so
  retry and breaker behavior can be exercised with no network. No real
  provisioning system is ever called.
- Orders are processed synchronously so the workflow is testable end to end
  with no queue; in production the same step definitions would run
  asynchronously behind a message queue.

## Layout

```
src/main/java/com/dharma/telecom/order/
  OrderApplication.java
  model/       Order, OrderStatus, OrderLine, Plan, Incident, FailureType
  dto/         CreateOrderRequest, OrderResponse, ResolveIncidentRequest
  service/     OrderService (workflow engine), CatalogCache (TTL cache),
               ProvisioningClient + SimulatedProvisioningClient,
               CircuitBreaker, TriageService, LatencyRecorder
  controller/  OrderController, OpsController
  exception/   GlobalExceptionHandler (one error shape)
src/test/java/com/dharma/telecom/order/
  OrderServiceTest.java  CatalogCacheTest.java  CircuitBreakerTest.java
  TriageServiceTest.java  OrderControllerTest.java
```

## Commerce pricing and OAuth2 scope guard (added Dec 10, 2026)

Added for the AT&T Senior Software Engineering role (R-126267, Bothell WA):
`service/PricingService` quotes checkout totals from a plan catalog with
promotion codes (`SAVE10` = 10% off; `SAVE20` = 20% off at/above $200;
unknown plans/promotions rejected), and `service/OAuthScopeGuard` checks an
OAuth2-style `Bearer` scope header (`orders:read` / `orders:write`) before a
write. Demo scope parsing only — no real token validation, catalog, or
payment system is claimed. Tests: `PricingAndScopeTest` (6 tests).
