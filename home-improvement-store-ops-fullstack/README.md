# Home Improvement Store Ops — Full-Stack

A full-stack store-operations app for a home-improvement retailer: a
Spring Boot 3 REST backend (Java 17) and a React 18 (Vite) frontend. It
covers the stack a Lowe's Software Engineer, Full Stack builds — React,
JavaScript/TypeScript, HTML, CSS, and Spring Boot Java microservices —
plus the SDLC, TDD/BDD, CI/CD, and DevOps practices the role asks for.

Built as the role project for the Lowe's Software Engineer, Full Stack
application (JR-02684821, Charlotte NC): enterprise-scale customer-facing
applications, event-driven architecture with Kafka, Docker, Kubernetes,
cloud-native development, and PostgreSQL/MongoDB-style data stores.

**Demo project. Synthetic data only.** No Lowe's affiliation, no real
store, product, order, or customer data, and no production system. All
SKUs, prices, and stock levels are invented seed data.

## What it does

**Product catalog** (`GET /api/products`, `POST /api/products`) — SKUs
with department, price (BigDecimal, scale 2), and unit. Filter by
department from the catalog panel.

**Per-store inventory** (`GET /api/stores/{storeId}/inventory`) — on-hand,
reserved, and available units per SKU. Adjustments (`POST .../adjust`):
- `RECEIVE` adds units (deliveries from a distribution center).
- `WRITE_OFF` removes damaged units, never below available stock.
- `COUNT` sets on-hand to an audited count, never below reserved units.

**Buy-online-pickup-in-store orders** (`POST /api/orders`) — a customer
places a pickup order at a store; the service prices every line from the
catalog, checks available stock for every line before reserving anything,
and reserves stock atomically per order. Replaying the same
`idempotencyKey` returns the original order instead of reserving twice.
Order lifecycle (state machine, illegal moves return 409):
`PLACED → READY_FOR_PICKUP → PICKED_UP`, with `CANCELLED` from PLACED or
READY_FOR_PICKUP. Cancelling releases the reservation; pickup consumes
it (on-hand and reserved both drop).

**Domain events** (`GET /api/events`) — every mutation appends an event
(`ORDER_PLACED`, `ORDER_READY_FOR_PICKUP`, `ORDER_PICKED_UP`,
`ORDER_CANCELLED`, `STOCK_ADJUSTED`) with a sequence number and a
summary. See "Event-driven seam" below.

**Health and metrics** — `GET /api/health` (liveness) and
`GET /api/metrics` (product/order/event counts, orders by status).

**Frontend** (React + Vite, in `frontend/`) — product catalog with a
department filter, store inventory panel with available stock, a pickup
order form, and an order board with Mark ready / Mark picked up / Cancel
actions. The Vite dev server proxies `/api` to the backend on :8080; the
production image serves the built bundle from nginx and proxies `/api` to
the backend Service.

## Event-driven seam (Kafka)

The `EventLog` is an in-memory append-only log: every entry maps 1:1 to a
message a Kafka producer would publish to a store-ops topic (same type,
entity id, and summary payload). No Kafka broker is bundled and no broker
is contacted; swapping the log for a `KafkaTemplate` publish keeps the
service and controller code unchanged. That is the documented seam, not a
live integration — the resume does not claim production Kafka work.

## Data stores

Repositories are in-memory with seed data (6 products, 2 stores) so the
service runs with no database. The repository interfaces are the seam
where PostgreSQL (products, inventory, orders) and MongoDB (event log)
would plug in; the README names them as deployment targets, not as live
integrations.

## Run it

Backend (Java 17, Maven):

```bash
cd backend
./run_tests.sh        # 18 tests
mvn spring-boot:run   # serves on :8080
```

Frontend (Node 24):

```bash
cd frontend
npm install
npm test              # 10 tests
npm run build         # production bundle in dist/
npm run dev           # Vite dev server on :5173, proxies /api to :8080
```

Docker and Kubernetes: `backend/Dockerfile` and
`frontend/Dockerfile` (multi-stage builds), `k8s/store-ops.yaml`
(Deployments + Services for both tiers). CI runs both test suites and the
frontend build on every push (`.github/workflows/ci.yml`).

## Tests

- Backend, 18 tests (`backend/src/test`): order creation totals and
  reserves stock, idempotency replay returns the same order, short stock
  fails the whole order, full pickup lifecycle consumes stock, illegal
  transitions are 409s, cancel releases the reservation, receive/write-off/
  count rules, and MockMvc coverage of the order, product, event, health,
  and metrics endpoints.
- Frontend, 10 tests (`frontend/src`): API client (endpoint paths,
  request bodies, server error messages), product catalog rendering, and
  order-board actions per status.

## API quick reference

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/products?department=` | List products |
| POST | `/api/products` | Add a product |
| GET | `/api/stores/{storeId}/inventory` | Stock rows for a store |
| POST | `/api/stores/{storeId}/inventory/adjust` | RECEIVE / WRITE_OFF / COUNT |
| POST | `/api/orders` | Create a pickup order |
| GET | `/api/orders?storeId=&status=` | List orders |
| POST | `/api/orders/{id}/ready` | Mark ready for pickup |
| POST | `/api/orders/{id}/pickup` | Mark picked up |
| POST | `/api/orders/{id}/cancel` | Cancel and release stock |
| GET | `/api/events?type=` | Domain event log |
| GET | `/api/health`, `/api/metrics` | Liveness, counts |
