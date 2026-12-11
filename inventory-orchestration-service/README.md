# Inventory Orchestration Service

A full-stack, event-driven inventory orchestration service for a
multi-warehouse retailer: a REST API plus a browser dashboard, with every
stock movement published as a schema-validated event — the shape of the
microservice a team would run behind an Inventory Orchestration domain.

Built for the Citi — Full Stack Developer (AVP), Inventory Orchestration
application (Req 261011970, Irving, TX): microservices, REST APIs,
event-driven messaging, containerisation and CI/CD.

Updated Dec 5, 2026 for the Flexport — Software Engineer II, Warehouse
Management Systems application (Greenhouse 8448613, Bellevue, WA): a full
WMS layer on top of the orchestration service — inbound receiving and
putaway, replenishment, outbound pick / pack / ship, and warehouse
automation integration. See "Warehouse Management Systems (WMS)" below.

**Demo project. Synthetic data only.** No real retailer, warehouse, order
history, or customer is involved, and nothing here is a production
deployment. All stock levels, SKUs, and orders are seeded demo data.

## What it does

- **Reserve & allocate** (`inventory_orchestration/service.py`) —
  `create_order` allocates cheapest-warehouse-first, so one order can split
  across DCs. Short stock produces a partial allocation plus a backorder
  instead of failing the order. Repeating a request with the same
  idempotency key returns the original order — no double reservation.
- **Fulfil & cancel** — fulfilment consumes the reservation and decrements
  on-hand stock; cancellation releases reserved units back to available.
  Both publish events, so shipping, billing, and replenishment services
  can react without calling this service.
- **Event bus** (`inventory_orchestration/events.py`) — models the Kafka
  topics (`inventory.reserved`, `inventory.released`,
  `inventory.allocated`, `inventory.restocked`, `order.fulfilled`,
  `order.backordered`, `order.cancelled`). Each topic has a schema, the way
  a Schema Registry enforces contracts; a bad event is rejected and never
  reaches the log. The log is append-only with sequence numbers, so
  consumers can replay from any point.
- **REST API + dashboard** (`inventory_orchestration/app.py`,
  `inventory_orchestration/ui.html`) — stock per SKU/warehouse, order
  create/fulfil/cancel, restock, the event feed, `/health`, and a
  Prometheus-format `/metrics` endpoint. The dashboard is a plain
  HTML/CSS/JavaScript page that calls the API: stock table, order form,
  order actions, live event feed.
- **Deployment** — `Dockerfile` (Python 3.12 slim), Kubernetes
  `Deployment` + `Service` manifests, and a GitHub Actions workflow that
  runs the tests and builds the image.

## Warehouse Management Systems (WMS) — added Dec 5, 2026

`inventory_orchestration/wms.py` (`WmsService`) wraps the orchestration
service and models the floor of a fulfillment warehouse, the way the
Flexport WMS team describes it: inbound, outbound, replenishment, order
management, inventory management, and warehouse-automation integrations.

- **Inbound** — `receive` books an ASN into the receiving area; `putaway`
  moves received units into bulk storage and on-hand stock at a named
  bin location. Putting away more than was received is rejected.
- **Replenishment** — a minimum level per SKU/warehouse pick face;
  `check_replenishment` opens one task per low face (capped by bulk
  stock, never duplicated while one is open), and `replenish` moves units
  from bulk storage onto the pick face. On-hand totals do not change —
  the units stay in the warehouse, they just change location.
- **Outbound** — `pick` takes an allocated order's units off the pick
  face (and refuses when the face is short, pointing at replenishment),
  `pack` packs a picked line, and `ship` ships only once every pick for
  the order is packed — then consumes the reservation and decrements
  on-hand stock, like fulfilment. Stock drops at ship time, not pick time.
- **Automation integration** — `dispatch_automation_task` hands a task
  (`convey`, `asrs_retrieve`, `sort`) to warehouse automation and
  `ack_automation_task` records its `done` / `failed` answer; a task can
  only be acked once.
- **Events** — every step publishes a schema-validated `wms.*` event
  (`wms.received`, `wms.putaway`, `wms.replenishment_requested`,
  `wms.replenished`, `wms.picked`, `wms.packed`, `wms.shipped`,
  `wms.automation_task`, `wms.automation_ack`), so WMS, automation and
  connected systems stay consistent without calling each other.
- **API** — `POST /v1/wms/receive`, `/v1/wms/putaway`,
  `GET /v1/wms/replenishment`, `POST /v1/wms/replenish`,
  `POST /v1/wms/pick|pack|ship`, `GET/POST /v1/wms/automation/tasks`,
  `POST /v1/wms/automation/tasks/{id}/ack`, `GET /v1/wms` (receiving /
  bulk / pick-face / on-hand per SKU and warehouse).

## Run it

```bash
python3 run_service.py          # http://localhost:8000
```

Then open the dashboard, place an order, and watch the event feed. Or
exercise the API directly:

```bash
curl -s localhost:8000/v1/inventory | python3 -m json.tool
curl -s -X POST localhost:8000/v1/orders \
  -H 'Content-Type: application/json' \
  -d '{"sku": "SKU-1001", "qty": 150, "idempotency_key": "demo-1"}'
curl -s 'localhost:8000/v1/events?topic=inventory.allocated'
```

## Tests

```bash
python3 -m pytest tests/ -q
```

21 tests: service allocation/backorder/idempotency, event-schema
enforcement and replay, and the live HTTP API on an ephemeral port.
16 more tests cover the WMS layer (`tests/test_wms.py`): receive/putaway,
replenishment, the pick/pack/ship flow and its guards, and automation
dispatch/ack — 37 tests in total, all passing.

## Pharmaceutical distribution layer — added Dec 10, 2026

Updated for the McKesson — Software Development Engineer role
(JR0153758, Irving TX / remote US): the lot-level backend rules a
pharmaceutical distributor enforces, in
`inventory_orchestration/pharma.py` with real SQL (sqlite3):

- **FEFO allocation** — orders draw earliest-expiry lots first (SQL
  `ORDER BY expiry`); expired and quarantined lots are never allocated,
  and short stock returns a visible partial allocation, not padding.
- **Cold chain** — refrigerated lots only allocate to orders flagged for
  refrigerated handling; a mismatch is rejected.
- **Audit trail + recall trace** — every allocation writes an audit row;
  `recall_trace(lot_id)` lists every order that received a lot.
- **Expiry-risk report** — SQL query for lots expiring within N days
  with stock still on hand.
- **Idempotent allocation** per order id, so a retried request in a
  distributed system never reserves twice.

The same FEFO rule is also implemented as a dependency-free C++17 core
in `cpp/fefo_allocator.hpp` (the kind of component a C++ backend/desktop
service links directly), with self-contained tests:
`./cpp/build.sh` (g++ -std=c++17). Honest limit: no MFC/Windows desktop
UI is claimed — the C++ is portable standard C++17.

7 new tests in `tests/test_pharma.py` — 44 tests in total, all passing,
plus the C++ test binary.

## Stores & supply-chain replenishment layer — added Dec 11, 2026

Updated for the Target — Engineer, Stores & Supply Chain application
(R0000476444, Brooklyn Park, MN): the store side of a retail network in
`inventory_orchestration/stores.py` (`StoreReplenishmentPlanner`):

- **Store levels** — per store/SKU on-hand, presentation minimum, capacity
  maximum, forecast daily sales and safety stock; `days_of_cover` and a
  lead-time-aware `needs_replenishment` trigger (forecast sales over the
  lead time breaching the presentation minimum).
- **DC-to-store planning** — `plan_replenishment` fills up to store
  capacity from distribution centers, shortest lead time first, consuming
  DC stock; a shortfall is reported in the plan, never padded. Planning is
  idempotent per key, so a retried request never double-ships.
- **Guest availability** — `available_to_promise` for pickup/checkout
  flows: on-hand minus reserved minus safety stock, never below zero.
- **Events** — each plan and shipment receipt appends an event record
  (`stores.replenishment_planned`, `stores.shipment_received`), the shape
  a Kafka producer would publish to a stores topic.

8 new tests in `tests/test_stores.py` — 52 tests in total, all passing,
plus the C++ test binary.
