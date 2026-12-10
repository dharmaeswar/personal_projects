# Technical Design — Home Improvement Store Ops

Demo project, synthetic data only. This document records the design
decisions behind the service so a new engineer can change it safely.

## Components

- `controller/` — REST endpoints only: parse, delegate, map status codes.
  No business rules live here.
- `service/` — business rules: `OrderService` (pricing, stock reservation,
  lifecycle transitions), `InventoryService` (receive / write-off / count
  guards), `ProductService` (catalog).
- `common/` — reusable library code shared across services.
  `MoneyTotals` is the single place money is rounded (BigDecimal, scale 2,
  HALF_UP); order totals call it instead of re-implementing arithmetic.
- `repository/` — in-memory stores with seed data. These interfaces are
  the seam where PostgreSQL (products, inventory, orders) and a document
  store for the event log would plug in; no live database is bundled.
- `frontend/` — React (Vite) catalog, inventory panel, order form and
  order board over the same REST API, with a shared `src/lib/api.js` client.

## Key behaviors

- **Idempotent order creation:** replaying an `idempotencyKey` returns the
  original order; stock is reserved once.
- **All-or-nothing reservation:** every line is stock-checked before any
  reservation, so a short line fails the whole order (409) with no partial
  hold.
- **Order state machine:** `PLACED -> READY_FOR_PICKUP -> PICKED_UP`, with
  `CANCELLED` from PLACED or READY_FOR_PICKUP. Illegal moves return 409.
  Cancel releases the reservation; pickup consumes it.
- **Inventory guards:** write-off never goes below available stock; an
  audited count never goes below reserved units.
- **Domain events:** every mutation appends to an append-only event log
  (`ORDER_PLACED`, `STOCK_ADJUSTED`, ...). The log is the documented seam
  for a Kafka producer; no broker is contacted.

## Testing and delivery

- Backend: JUnit 5 + MockMvc, including given/when/then behavior specs for
  the shared `MoneyTotals` library. Frontend: Vitest + Testing Library.
- CI (`.github/workflows/ci.yml`) runs both suites and the frontend build
  on every push. Docker multi-stage images and Kubernetes manifests under
  `k8s/` cover deployment; they are demo-scale, not production operations.

## Known limits

In-memory state resets on restart; there is no authentication, payment, or
real store integration. Prices, SKUs, and stock levels are invented.
