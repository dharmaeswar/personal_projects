# Python Backend API Service — Installment-Loan Checkout

A Python backend service for pay-over-time checkout, in the domain of a
fintech lender (installment loans at checkout). It exposes a small REST API:
create an installment loan, fetch its amortization schedule, and apply
payments against it.

Built for the Affirm — Software Engineer II, Backend application
(Greenhouse job ID 8196112003). Updated Dec 10, 2026 for the Affirm —
Software Engineer I, Backend role (Greenhouse 8222697003, refund
experience team): a refund module (`payments_api/refunds.py`) on top of
the loan service — the JD team's customer-facing refund shape.
Updated Dec 15, 2026 for the Robinhood — Software Engineer II, Backend
role (Greenhouse 8477890, Brokerage / Incentives / Identity teams): a
brokerage backend module (`payments_api/brokerage.py`) — a Kafka-shaped
partitioned event log (key partitioning, consumer offsets, lag,
at-least-once delivery), an identity gate (KYC status, fraud-score
threshold, sanctions hit), and an incentives rewards engine issuing
deposit-match rewards with per-account caps and exactly-once issuance
per event key under redelivery. Synthetic data only; the event log is
in-memory and is not a Kafka client. 10 brokerage tests
(`tests/test_brokerage.py`); full suite 191 tests passing.
Updated Dec 17, 2026 for the Gauntlet — Software Engineer (Early
Career) role (Lever 2e8b0930-3890-444d-8bce-ff30228f9565): a
strategy-vault accounting module (`payments_api/vaults.py`) — deposits
and withdrawals priced at NAV per share with idempotency keys,
management/performance fee accrual against a high-water mark,
target-allocation rebalance plans with drift tolerance, and a
reconciliation pipeline comparing the internal ledger against an
external position feed (matched / missing / extra / value-mismatch
breaks). Synthetic data only; the external feed is an in-memory list,
not a blockchain client — no chain, protocol, or smart-contract calls
and no onchain/DeFi claim. 11 vault tests (`tests/test_vaults.py`);
full suite 202 tests passing.

## What it does

- `POST /v1/checkout` — create a loan from principal, APR, term, merchant
  and customer. Validates every field and returns the loan with its total
  due. Accepts an `Idempotency-Key` header: a retried checkout with the same
  key returns the original loan instead of creating a duplicate.
- `GET /v1/loans/{id}` — loan summary (status, paid amount, total due).
- `GET /v1/loans/{id}/schedule` — the monthly amortization schedule.
- `POST /v1/loans/{id}/payments` — apply a payment; overpayments are
  rejected and the loan flips to `paid_off` when fully paid.
- `GET /health` — liveness check.

Refund experience (`payments_api/refunds.py`, added Dec 10, 2026):

- `POST /v1/loans/{id}/refunds` — apply a merchant refund (amount +
  reason: returned item, merchant cancelled, duplicate charge, price
  adjustment, other). Cumulative refunds are capped at the loan
  principal, so a duplicated merchant webhook cannot refund the same
  purchase twice. Accepts an `Idempotency-Key` header: a retry returns
  the original refund instead of moving money again.
- The refund first reduces the remaining balance; any part beyond it
  (the customer already paid more than is now owed) is recorded as
  customer credit to be returned, never silently dropped. A fully
  refunded loan closes as `refunded`.
- Every refund carries a plain-language explanation ("Your remaining
  balance was reduced by $30.00 to $90.00") and a status timeline
  (received -> processed) for a customer-facing surface.
- `GET /v1/loans/{id}/refunds` — refund summary and history for a loan;
  `GET /v1/refunds/{id}` — one refund with its timeline.
- 9 refund tests (`tests/test_refunds.py`): validation, partial and
  full refunds, customer credit, principal cap, idempotent retry,
  payment-after-refund balance, and live HTTP round trips. Full suite:
  142 tests passing (Dec 10, 2026).

It also has a Communications Platform module (`payments_api/comms.py`)
for transactional messaging about the loan product:

- `POST /v1/comms/messages` — render a template (`payment_due`,
  `payment_received`, `loan_approved`) and deliver it to the user's
  enabled channels (email, SMS, push, Slack, Teams, WhatsApp). Accepts an
  `Idempotency-Key` header: a retried send returns the original message
  instead of delivering twice.
- `GET /v1/comms/messages/{id}` — message record with per-channel
  delivery status and provider confirmation ids.
- `GET /v1/comms/delivery` — delivery monitoring: attempts, delivered,
  failed, delivery rate, per channel.
- `GET` / `POST /v1/comms/preferences/{user_id}` — per-user enabled
  channels and digest opt-in; sends only go to enabled channels.
- `POST /v1/comms/digest` — group several messages into one digest per
  user and channel instead of one notification each.

Comms engineering points that match the role:

- **Templating** — `{{placeholder}}` templates; a missing variable fails
  the send instead of delivering a broken message.
- **Provider abstraction** — a `DeliveryProvider` interface; the simulated
  provider stands in for real providers (email / SMS / push / Slack /
  Teams / WhatsApp) and can fail transiently to exercise retries. No real
  provider is called.
- **Idempotent delivery** — safe client retries, backed by the same
  idempotency store as checkout.
- **Safe retries with confirmed delivery** — each channel delivery is
  retried with exponential backoff (bounded attempts) and only marked
  delivered on provider confirmation; exhausted retries are recorded as
  failed, never lost silently.
- **User preferences** — sends respect per-user channel opt-ins.
- **Delivery monitoring** — every attempt is logged; the summary endpoint
  reports counts and delivery rate per channel.

Engineering points that match the role:

- **Correct money math** — amounts are integer cents; the schedule always
  closes to exactly zero (the last installment absorbs rounding).
- **Idempotency** — safe client retries, backed by a thread-safe store.
- **Retry with exponential backoff** — the checkout writes through to a
  downstream ledger with bounded retries (3 attempts, 50ms / 100ms delays).
- **Input validation** — principal $1–$100,000, APR 0–36%, term 3–60 months,
  strict id formats; bad input returns 400 with a clear error.
- **Structured logging** — one JSON log line per request (method, path,
  status, latency).
- **Threaded HTTP server** — `ThreadingHTTPServer`, thread-safe stores.

It also has an Insurance Policy & Claims module
(`payments_api/insurance.py`), added for the Mercury Insurance —
Software Engineer II (Java) application. No Java toolchain was available
in the build environment, so the insurance domain is implemented in this
same Python service instead of as a separate Java/Spring Boot service; the
patterns are the ones the Java role asks for (REST resources, validation,
integer-cents money math, event publishing, caching, thread-safe stores).

- `POST /v1/policies` — create an auto or home policy from coverage
  limit, deductible, term (6 or 12 months), state and holder. The premium
  is computed in integer cents from the coverage limit, a per-type base
  rate, a deductible credit, a state factor and the term. Publishing a
  `policy.created` event and warming the premium-quote cache.
- `GET /v1/policies/{id}` — policy summary (coverage, deductible, premium).
- `GET /v1/policies/{id}/quote` — premium quote, served from the TTL
  cache when warm (`"cached": true`).
- `POST /v1/policies/{id}/claims` — file a claim; the amount must be
  positive and within the coverage limit. Publishes `claim.filed`.
- `GET /v1/policies/{id}/claims` — claims filed on a policy.
- `POST /v1/claims/{id}/settle` — `{"decision": "approve" | "deny"}`.
  An approved claim settles with payout = amount − deductible (floored
  at zero) and publishes `claim.settled`; a denied claim pays zero.
- `GET /v1/events` — published domain events, optionally filtered with
  `?topic=claim.settled`.

Insurance engineering points that match the role:

- **REST resources with validation** — policies and claims are separate
  resources with strict field validation; bad input returns 400, unknown
  ids return 404, and a claim above the coverage limit is rejected.
- **Event publishing** — `EventPublisher` records domain events with
  Kafka-style topics, keys and per-topic offsets (`policy.created`,
  `claim.filed`, `claim.settled`). It is an in-memory stand-in, not a
  Kafka broker; a real producer would publish the same records to Kafka.
- **Caching** — `QuoteCache` is a TTL cache for premium quotes with the
  same get/set shape as a Redis cache; a real deployment would back it
  with Redis.
- **Correct money math** — premiums and payouts are integer cents;
  payouts never exceed the coverage limit and never go below zero.
- **Thread-safe stores** — policies, claims, events and quotes are held
  behind locks, like the loan store.

It also has a Retail Orders & Inventory module
(`payments_api/retail.py`), added for the Home Depot — Software
Engineer 2 application: a product catalog and customer orders that
reserve stock, in the shape of a small retail microservice (catalog,
inventory and orders as separate resources behind one API).

- `POST /v1/products` — create a product from a unique SKU, name, unit
  price (integer cents) and opening stock. A duplicate SKU is rejected.
  Publishes a `product.created` event.
- `GET /v1/products/{id}` — product summary with on-hand stock.
- `POST /v1/products/{id}/restock` — `{"quantity": n}` adds stock.
- `POST /v1/orders` — place an order of `{sku, quantity}` lines for a
  customer. Stock is reserved **atomically**: if any line is short or a
  SKU is unknown, the whole order is rejected and no stock changes.
  Totals are subtotal + 8% sales tax (integer cents, rounded half-up).
  Publishes `order.placed`, plus `inventory.low` for each product the
  reservation pushed to or below the low-stock threshold (5).
- `GET /v1/orders/{id}` — order summary with line prices snapshotted at
  placement time, subtotal, tax and total.
- `POST /v1/orders/{id}/fulfill` — a placed order becomes `fulfilled`;
  publishes `order.fulfilled`.
- `POST /v1/orders/{id}/cancel` — a placed order becomes `cancelled`
  and its stock goes back on the shelf; publishes `order.cancelled`.
  Terminal orders reject further transitions.
- `GET /v1/inventory/low-stock` — products at or below the threshold.

Retail engineering points that match the role:

- **Microservice resources** — catalog, inventory and orders are
  separate REST resources with their own validation, like the services
  a retail platform splits by domain.
- **Atomic stock reservation** — check-and-decrement for every line
  happens under one lock, so two lines can never oversell the last unit
  and a failed order leaves inventory untouched.
- **Correct money math** — prices, subtotals, tax and totals are
  integer cents; tax rounds half-up to the cent, never floats.
- **Event publishing** — order and inventory events reuse the same
  Kafka-style `EventPublisher` as the insurance module.
- **Thread-safe store** — products and orders sit behind one lock, like
  the loan and policy stores.

## What runs where / what is simulated

- **Real:** the HTTP API, the amortization math, validation, idempotency,
  retry logic, logging — all run locally with the Python 3.11+ standard
  library only. No third-party packages are needed to run the service.
- **Simulated:** the downstream ledger is a `SimulatedLedger` class that
  records the loan in memory and can be told to fail transiently so the
  retry path is exercised. Loans live in an in-memory store (no database);
  restarting the service clears them. There is no real money, no real
  merchant, and no AWS / MySQL / Kubernetes deployment here — the service
  is written so those could be added behind the store and ledger interfaces.

## Run it

```bash
python run_service.py        # listens on http://127.0.0.1:8000
```

```bash
curl -X POST http://127.0.0.1:8000/v1/checkout \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-1' \
  -d '{"principal_cents": 120000, "apr_bps": 1500, "term_months": 12,
       "merchant_id": "merchant_1", "customer_id": "cust_42"}'
# -> {"id": "loan_000001", ..., "total_due_cents": 129972, "status": "active"}

curl http://127.0.0.1:8000/v1/loans/loan_000001/schedule
```

## Deposits & Insights extension (Dec 4, 2026 — Chime Software Engineer, Deposits & Insights, Greenhouse 8944925002)

A backend module over members' transactions and spending data (`payments_api/insights.py`),
built for the Deposits & Insights team: Spending Insights, Planner, Sweepstakes, and the
feature flags experiments run behind.

- `POST /v1/insights/transactions` — record a deposit or a categorized spending transaction
  (10 categories: groceries, dining, transport, housing, utilities, entertainment, shopping,
  health, subscriptions, other). All money is integer cents; bad category, date, or amount
  returns 400.
- `GET /v1/insights/{member_id}?month=YYYY-MM` — Spending Insights: total spent and deposited,
  savings rate, spend by category with shares, top category, and month-over-month change
  against the prior month.
- `POST /v1/insights/planner` + `GET /v1/insights/planner/{id}` +
  `POST /v1/insights/planner/{id}/contributions` — savings goals with target, progress %,
  months to goal (ceiling of remaining / monthly contribution), and status
  (`funded` / `on_track` / `needs_more` / `needs_contribution`); contributions cap at the target.
- `POST /v1/insights/sweepstakes/deposits` + `GET /v1/insights/sweepstakes/{member_id}?month=`
  — deposits of $25+ earn 1 entry per whole $100, capped at 10 entries per member per month.
- `GET /v1/insights/flags/{name}?member_id=` — deterministic percentage-rollout flags
  (SHA-256 bucket per member, so one member always sees the same value); seeded flags:
  `spending_insights_v2` at 50%, `planner_onboarding` at 100%.
- Demo: `python run_insights_demo.py` seeds one member's Nov/Dec activity and writes
  `insights_demo_report.json` (Dec spending $820.00 on $3,200.00 deposited, 74.38% saved;
  Planner goal 33.33% funded, 4 months to goal; 10 sweepstakes entries).

## Verified results — Deposits & Insights extension (Dec 4, 2026, Python 3.12, pytest)

```
133 passed in 4.80s
```

- 13 new insights tests: summary totals/categories/MoM, empty-month and cross-member
  isolation, validation rejections, planner math and funding cap, sweepstakes entry
  rules and monthly cap, deterministic flag rollout, and HTTP end-to-end for all
  eight new endpoints (201/200/400/404 paths).

## Verified results (Nov 18, 2026, Python 3.12, pytest)

```
31 passed in 0.62s
```

- 24 unit tests: installment math, validation, payments, idempotency, retry.
- 7 integration tests: live HTTP server on a real socket (health, checkout,
  validation 400, idempotent re-checkout creating no duplicate loan,
  payment flow to `paid_off`, 404s).

## Verified results — Communications Platform extension (Nov 20, 2026)

```
51 passed in 2.01s
```

- 20 new comms tests: template rendering and missing-variable errors,
  preference filtering and opt-in, idempotent send delivering once,
  transient provider failure retried then confirmed (2 failures + 1
  success), persistent failure recorded as failed, multi-channel partial
  delivery, delivery monitoring counts and rate, digest grouping, and a
  live-server HTTP flow (send, idempotent re-send, fetch, monitoring,
  preferences, digest, 400 on a missing variable, 404 on an unknown id).
- The 31 earlier tests still pass unchanged.

Worked example, verified by a live run: `POST /v1/comms/messages` with
template `payment_due` for `cust_42` returns `msg_000001`, status
`delivered`, provider id `email_msg_000001`; `GET /v1/comms/delivery`
then reports 1 attempt, 1 delivered, delivery rate 1.0.

Worked example, verified by a live run: a $1,200 loan at 15% APR over
12 months costs 12 × $108.31 = $1,299.72 total ($1,200 principal +
$99.72 interest). First installment: $93.31 principal + $15.00 interest;
last installment closes the balance to exactly $0.

## Verified results — Insurance Policy & Claims extension (Nov 20, 2026)

```
68 passed in 2.69s
```

- 17 new insurance tests: premium math (auto/home rates, deductible
  credit cap and rate floor, 6- vs 12-month terms, state factors),
  validation rejections, claim payout = amount − deductible, claim above
  the coverage limit rejected, deny and double-settle rejected, quote
  cache TTL expiry, event offsets and topic counts, and a live-server HTTP
  flow (create policy, fetch it, cached quote, file a claim, list claims,
  settle with payout, event feed, 400 on bad input, 404 on unknown ids).
- The 51 earlier tests still pass unchanged.

Worked example, verified by a live run: `POST /v1/policies` for an auto
policy ($25,000 coverage, $500 deductible, 12 months, NY) returns
`pol_000001` with premium $825.00; `GET /v1/policies/pol_000001/quote`
returns the same premium with `"cached": true`; a $2,000 claim settles
with payout $1,500 ($2,000 − $500 deductible) and a `claim.settled`
event appears on `GET /v1/events?topic=claim.settled`.

## Verified results — Retail Orders & Inventory extension (Nov 20, 2026)

```
84 passed in 2.94s
```

- 16 new retail tests: tax rounding (half-up), product and order
  validation, duplicate SKU rejection, order totals with stock
  reservation, insufficient stock rejected with inventory untouched
  (atomicity across lines), unknown SKU, low-stock reporting at the
  threshold, cancel returning stock, terminal-state transitions
  rejected, restock validation, and a live-server HTTP flow (create
  product, place order, stock drop, `order.placed` + `inventory.low`
  events, low-stock listing, fulfill, cancel-after-fulfill rejected,
  400s and 404s).
- The 68 earlier tests still pass unchanged.

Worked example, verified by a live run: `POST /v1/products` for a
cordless drill (SKU-100, $129.99, stock 10) returns `prd_000001`; an
order for 2 returns `ord_000001` with subtotal $259.98, tax $20.80 and
total $280.78, the product's stock drops to 8, and an `order.placed`
event appears on `GET /v1/events?topic=order.placed`.

It also has a Self-Hosted Enterprise Server Operations module
(`payments_api/enterprise.py`), added for the GitHub — Software
Engineer II, Enterprise Server application. It models the operations
side of a self-hosted enterprise developer platform: the same software
as the hosted service, deployed on a customer's own on-premises data
center or cloud, where engineers plan, monitor and troubleshoot the
deployment remotely.

- `POST /v1/enterprise/instances` — register a self-hosted instance
  (name, environment `on-premises` or `cloud`, version, node count).
- `GET /v1/enterprise/instances/{id}` — instance summary with aggregate health.
- `POST /v1/enterprise/instances/{id}/checks` — record a per-service
  health check for `web`, `git`, `redis`, `mysql`, `queue` (resque) or
  `search`, with status `ok` / `degraded` / `down` and latency.
- `GET /v1/enterprise/instances/{id}/health` — aggregate health
  (`healthy`, `degraded`, `down`, `unknown`) plus the latest status of
  every service.
- `POST /v1/enterprise/instances/{id}/upgrades` — plan a rolling
  upgrade to a newer version: requires a backup first, splits the
  nodes into batches, and puts a health gate between batches.
- `GET /v1/enterprise/instances/{id}/diagnostics` — a troubleshooting
  bundle: instance summary, per-service status, active alerts and
  upgrade plans.
- `GET /v1/enterprise/alerts` — active alerts across all instances.

Enterprise engineering points that match the role:

- **Health aggregation** — one down service makes the instance down;
  a degraded service makes it degraded; no checks yet means unknown.
- **Alerting on failure streaks** — two consecutive failed checks on
  one service raise an alert; a passing check resolves it, so a single
  transient blip pages nobody.
- **Safe rolling upgrades** — the target version must be newer, a
  backup is required before planning, and batches only proceed past a
  health gate, so a bad upgrade stops before it takes the whole
  instance down.
- **Diagnostics for remote troubleshooting** — one bundle carries the
  instance state, latest service statuses, active alerts and upgrade
  plans, the way an on-call engineer triages a customer site.
- **Validation** — instance, check and upgrade payloads are validated
  (environment, semver versions, node count 1–64, known services);
  bad input returns 400, unknown instances return 404.

All state is in-memory and simulated: no real cluster, container
orchestrator or customer site is contacted, and no production GitHub
Enterprise Server deployment is claimed.

## Verified results — Self-Hosted Enterprise Server Operations extension (Nov 21, 2026)

```
102 passed in 3.46s
```

- 18 new enterprise tests: instance/check/upgrade validation, health
  aggregation (unknown, healthy, degraded, down), alert on two
  consecutive failures and resolution on a passing check, single
  failure raising no alert, upgrade batching covering all nodes and an
  explicit batch size, and a live-server HTTP flow (register instance,
  record checks, alert raised, health read, upgrade planned, diagnostics
  bundle, 400 on an older target version, 404 on an unknown instance).
- The 84 earlier tests still pass unchanged.

Worked example, verified by a live run: `POST /v1/enterprise/instances`
for `acme-ghes` (on-premises, version 3.14.2, 6 nodes) returns
`inst_000001`; two failed `redis` checks raise alert `alrt_000001`;
`POST /v1/enterprise/instances/inst_000001/upgrades` to 3.15.0 plans
3 batches of 2 nodes each with a health gate; the diagnostics bundle
reports health `down` with 1 active alert and 1 upgrade plan.

It also has an Identity Analytics module (`payments_api/identity.py`),
added for the Amazon — Software Development Engineer II, AWS Identity
Analytics application. It models the data-platform side of an
identity-analytics service: raw IAM/STS-style auth events are ingested
from many identity services, validated and de-duplicated, transformed
into structured per-principal features, and served to ML models and LLM
agents through a feature-lookup and query API, with data-quality and
freshness checks raising alerts when a source goes stale.

- `POST /v1/identity/events` — ingest a batch of auth events
  (`event_id`, `principal`, `service`, `action`, `outcome`,
  `timestamp`, `source_ip`, `region`). Returns accepted / duplicates /
  rejected counts; invalid events are counted with their error, never
  lost silently. A retried event with the same `event_id` is a
  duplicate, not a second event.
- `GET /v1/identity/events` — raw events, optionally filtered with
  `?principal=&service=&action=&outcome=` and `&limit=`.
- `GET /v1/identity/features/{principal}` — the transformed feature
  record for one principal: event counts by outcome, denial rate,
  high-denial flag, distinct services and actions, first/last seen.
  This is what an ML model or LLM agent reads instead of raw logs.
- `POST /v1/identity/query` — filtered event query for ML models /
  LLM agents (`principal`, `service`, `action`, `outcome`, `limit`
  1–500).
- `GET /v1/identity/quality` — data-quality and freshness summary:
  total events, duplicates, rejected, invalid rate, per-service counts
  with latest timestamp, lag behind the newest event, and staleness
  (threshold 3600s). Runs the freshness check first, so stale services
  raise alerts here.
- `GET /v1/identity/alerts` — active identity-pipeline alerts.

Identity engineering points that match the role:

- **Ingestion with validation and de-duplication** — events are
  validated (known identity service, outcome in
  success/denied/error, non-negative epoch timestamp, no far-future
  timestamps) and de-duplicated by `event_id`, like an idempotent
  ingestion pipeline.
- **Transformation into queryable features** — raw events become
  structured per-principal feature records (counts by outcome,
  denial rate, distinct services/actions, first/last seen) that a
  model or agent can look up directly.
- **Serving layer for ML models and LLM agents** — feature lookup
  plus a filtered query API with a bounded limit, the same shape a
  real model-serving layer exposes.
- **Data quality, freshness and alerting** — invalid events are
  rejected and counted with an invalid rate; a source service whose
  newest event lags the newest event anywhere by over 3600s raises
  one stale-service alert, and a fresh event from that service
  resolves it, so a single late batch pages nobody twice.
- **Thread-safe store** — events, alerts and counters sit behind one
  lock, like the loan, policy and retail stores.

All state is in-memory and simulated: there is no real Kafka broker,
no petabyte-scale store and no real IAM/STS feed. The in-memory event
store is a stand-in for a real ingestion pipeline and warehouse, and
the feature records are a stand-in for a real feature store. Nothing
here contacts AWS.

## Verified results — Identity Analytics extension (Nov 23, 2026)

```
120 passed in 4.00s
```

- 18 new identity tests: event validation (unknown service, bad
  outcome, missing principal, negative and far-future timestamps),
  query validation, ingest de-duplication, batch accepted /
  duplicates / rejected counts, feature aggregation (counts by
  outcome, denial rate, distinct services, first/last seen),
  high-denial flagging, unknown principal with no features, query
  filters and limit, stale-service alert raised once and resolved by
  a fresh event, fresh services raising no alert, quality-summary
  rejection counts, and a live-server HTTP flow (ingest, features,
  query, quality, 404 on an unknown principal, 400 on a non-list
  batch and a bad query limit).
- The 102 earlier tests still pass unchanged.

Worked example, verified by a live run: `POST /v1/identity/events`
with 3 events for `alice` (2 success, 1 denied) returns
`{"accepted": 3, "duplicates": 0, "rejected": 0}`; re-sending one of
them plus an event from service `s3` returns `{"accepted": 0,
"duplicates": 1, "rejected": 1}`; `GET /v1/identity/features/alice`
returns 3 total events, denial rate 0.3333, services `["iam",
"sts"]`; `GET /v1/identity/quality` reports 3 events, invalid rate
0.25, and no stale service.

## Layout

```
payments_api/
  app.py          HTTP layer, routing, structured logging
  models.py       validation, amortization schedule, Loan
  idempotency.py  idempotency store, retry w/ backoff, simulated ledger
  comms.py        templates, providers, preferences, delivery, digesting
  insurance.py    policies, premium math, claims, events, quote cache
  retail.py       products, inventory, orders, tax math
  enterprise.py   self-hosted instances, health checks, alerts, upgrades
  identity.py     identity events, features, serving query, quality/freshness
  insights.py     deposits & insights: transactions, spending summary, planner, sweepstakes, flags
run_service.py    entry point
run_insights_demo.py  demo: seeds one member, writes insights_demo_report.json
tests/
  test_service.py unit tests
  test_api.py     integration tests against a live server
  test_insights.py  deposits & insights unit + integration tests
  test_comms.py   comms unit + integration tests
  test_insurance.py insurance unit + integration tests
  test_retail.py  retail unit + integration tests
  test_enterprise.py enterprise unit + integration tests
  test_identity.py identity unit + integration tests
```

## Tests

```bash
pip install pytest
python -m pytest tests/ -q
```

## CX telemetry & lifecycle insights (added Dec 10, 2026)

Updated for the Cisco — Backend Software Engineer application
(req 2031267, CX Engineering / Cisco IQ, Austin hybrid): a
customer-experience infrastructure module (`payments_api/cx_telemetry.py`)
for monitoring device health, automating operational workflows, and
surfacing predictive lifecycle insights from telemetry streams.

- `POST /v1/cx/devices` — register a device (model, site, software
  version, recommended version, lifecycle end date); ids and versions
  are validated, duplicates rejected.
- `POST /v1/cx/devices/{id}/telemetry` — ingest a telemetry sample
  (CPU/memory %, interface errors, latency); JSON/YAML config text is
  parsed with a regex to extract the hostname.
- `GET /v1/cx/devices/{id}/insights` — health score (0–100) with
  findings (cpu_saturated, memory_pressure, interface_errors_high,
  latency_high), days to lifecycle end, upgrade availability, and
  queued automation actions (open_support_case, schedule_upgrade,
  plan_refresh), each queued at most once per device.
- `GET /v1/cx/fleet/summary` — healthy / degraded / critical counts
  across the registered fleet.
- `schema_cx.sql` — the PostgreSQL schema the in-memory store mirrors
  row for row (devices, telemetry_samples, automation_actions with a
  unique constraint backing the once-per-device action rule, plus a
  latest-sample-per-device view).
- 20 CX tests (`tests/test_cx_telemetry.py`): validation, config
  parsing, health scoring, lifecycle/upgrade actions, fleet summary,
  and live HTTP round trips. Full suite: 162 tests passing
  (Dec 10, 2026).

## Network device inventory (Dec 12, 2026, Cisco SWE I 2023935)

`payments_api/network_devices.py`: register network devices
(router/switch/access point/firewall) with validated management IPs
(duplicates rejected), record heartbeat health samples
(online/degraded/offline + CPU percent), and summarize fleet health
by status and site with an online rate. Thread-safe in-memory store.
13 new tests in `tests/test_network_devices.py`; full suite 175 passing.

## Core-banking conversion / install planning (Jack Henry Install Programmer Analyst 17694, Dec 12, 2026)

`payments_api/core_conversion.py` (synthetic; no vendor core system claimed):
validates source-to-target customer/account field mapping (product codes
CHECKING->DDA, SAVINGS->SAV, CD->COD, LOAN->LN), reconciles source vs
target balance totals, names every break (duplicate, unmapped product,
missing/extra account, customer/product/balance mismatch), and gates
cutover on an install checklist (mapping sign-off, mock conversion,
balance reconciliation, interface testing, rollback plan). Open breaks
block cutover. 6 tests in `tests/test_core_conversion.py`, all passing.
