# Venmo Platform Payments Backend

A peer-to-peer payments platform backend in the shape of PayPal Venmo's
Identity & Platform team: user identity and KYC verification levels,
a double-entry ledger, idempotent P2P payments, money requests and
refunds, a Kafka-shaped event bus, a Redis-shaped cache, compliance
screening with a hash-chained audit trail, a REST API, and Terraform
infrastructure as code for the AWS stack.

Built as the role project for the **PayPal — Senior Software Engineer,
Venmo Platform (Req R0137289, San Jose CA)** role. Updated Dec 1, 2026
for the **Clera — Product Engineer (Software Engineer)** role (Ashby
17e6d532-8c3f-47b7-9504-67664a25efe0): API authentication with scoped
keys and per-key rate limiting, SQL product analytics, a PostgreSQL
schema, and a CI workflow — the JD's stated needs the first version
did not cover. Updated Dec 10, 2026 for the **Affirm — Software
Engineer I, Fullstack (Disputes Platform)** role (Greenhouse
8221921003, Remote US): a customer dispute and refund-resolution
workflow (`venmo/disputes.py`) with evidence, review, refund/denied
resolution, a plain-language customer status view, REST routes, and a
declarative React status component (`frontend/DisputeStatus.jsx`).
Updated Dec 11, 2026 for the **PayPal — Software Engineer
(R0139261, New York City / Austin; Venmo Commerce and Pay with
Venmo)** role: merchant onboarding, business profiles and commerce
discovery (`venmo/merchants.py`) — the JD's stated backend scope
besides checkout.

All data is synthetic. No real payments move, no real KYC is performed,
no broker, cache server, or cloud resource is contacted. The Terraform
in `iac/` is declarative only and has never been applied.

## What it does

- **Identity** (`venmo/identity.py`) — register users (validated email
  and E.164 US phone), upgrade verification levels from documents
  (STANDARD needs one accepted document; VERIFIED needs two including
  SSN last-4), per-level daily/monthly send limits.
- **Ledger** (`venmo/ledger.py`) — Decimal balances, external funding,
  debit+credit transfer postings, double-entry invariant check
  (sum of balances == total funded).
- **Payments** (`venmo/payments.py`) — send, request, approve, decline,
  refund. Sends are idempotent: a retry with the same key returns the
  original receipt instead of moving money twice. Daily/monthly limits,
  compliance screening, and balance-cache invalidation are enforced
  before money moves.
- **Events** (`venmo/events.py`) — Kafka-shaped bus: 8 partitions by
  key hash, per-group consumer offsets, dead-letter queue for failed
  handler deliveries.
- **Cache** (`venmo/cache.py`) — Redis-shaped store with TTL, used for
  balance reads (30s) and idempotency keys (24h). Injectable clock so
  tests expire keys without sleeping.
- **Compliance** (`venmo/compliance.py`) — blocked-payee list (synthetic
  test identifiers only), velocity limits (20 payments/hour), review
  flag at $5,000+, and a hash-chained append-only audit trail with
  `verify_chain()`.
- **API** (`venmo/api.py`) — REST routes for users, verification,
  funding, balances, payments, requests, and refunds. Standard library
  only (no Flask installed here); the routing is factored into a pure
  `handle()` so tests call it without a socket. `python3 -m venmo.api`
  serves it on 127.0.0.1:8080. Pass an `ApiKeyAuth` to `Api(...)` to
  enforce authentication: `/health` stays public, GET routes need the
  `read` scope, POST routes need `write`, and each call spends one
  rate-limit token (401 unknown key, 403 wrong scope, 429 over budget).
- **Auth** (`venmo/auth.py`, added Dec 1, 2026) — in-memory API keys
  with scopes and per-key token-bucket rate limiting (injectable clock
  so tests advance time without sleeping). Keys are random hex strings
  held in memory; there is no password hashing, OAuth, or persistence,
  and none is claimed.
- **Analytics** (`venmo/analytics.py`, added Dec 1, 2026) — product
  and system performance over the payment store: daily volume, payment
  outcomes and refund rate, the money-request funnel, top senders, and
  the compliance review-flag rate. Each function documents the
  PostgreSQL query it mirrors.
- **Schema** (`schema.sql`, added Dec 1, 2026) — PostgreSQL DDL for
  users, ledger entries, payments, money requests, platform events,
  and the audit trail, with the indexes the analytics queries use.
  Declarative only; never applied to a real database.
- **CI** (`.github/workflows/ci.yml`, added Dec 1, 2026) — runs pytest
  and the demo on every push and pull request. It is the service's CI
  template: GitHub Actions only reads workflows at the repository
  root, so it is copied to `.github/workflows/` at the root when this
  service is deployed as its own repository.
- **Disputes** (`venmo/disputes.py`, added Dec 10, 2026) — a customer
  opens a dispute on a completed payment (one open case per payment,
  idempotent open, payer-only), adds evidence, and the case moves
  open → under_review → resolved_refund / resolved_denied / withdrawn.
  A refund resolution reuses the existing refund path, so money returns
  exactly once; a denied resolution moves no money. Every step
  publishes an event and lands in the hash-chained audit trail.
  `customer_status()` returns the plain-language view model (headline,
  next step, amount, timeline, can-add-evidence) behind
  `GET /v1/disputes/{id}`, rendered by the standalone declarative React
  component in `frontend/DisputeStatus.jsx` (no bundled frontend app is
  claimed).
- **Observability** (`venmo/observability.py`) — counters, latency
  samples, structured logs, and a summary view.
- **IaC** (`iac/`) — Terraform for AWS: VPC, ECS Fargate API service,
  Postgres ledger DB, ElastiCache Redis, MSK Kafka, SQS dead-letter
  queue, CloudWatch alarms.

## How to run

```bash
pip install -r requirements.txt   # pytest only (dev)
python3 -m pytest -q              # 67 tests
python3 run_demo.py               # end-to-end demo, writes demo_report.json
python3 -m venmo.api              # serve the API on 127.0.0.1:8080
terraform -chdir=iac init         # validates the IaC (plan needs AWS creds)
```

## Demo result (synthetic users)

Alice (verified, funded $1,000) sends Bob $120 for concert tickets; the
retry with the same idempotency key returns the same payment id and
moves no money twice. Bob requests $25, Alice approves, the payment is
refunded. A send to a blocked test payee is refused by compliance.
Final balances: Alice $880.00, Bob $170.00. Ledger invariant holds,
audit chain verifies, 3 payment events consumed by the demo group.
The demo report now also includes a product-analytics snapshot
(`analytics` in `demo_report.json`): 1 completed payment of $120.00
that day, 1 refunded, request funnel 1/1 converted, no review flags.

## Honest limits

- Single-process, in-memory stores: no Postgres, Redis, or Kafka broker.
- The API is stdlib `http.server`, not Django/Flask — the route and
  payload shapes mirror a Flask service, but it is not a Flask app.
- Compliance screening uses a synthetic blocked list and velocity rules;
  it is not a sanctions vendor, and no real KYC is performed.
- The Terraform has never been applied; no AWS resources exist.
- Limits are calendar-day / calendar-month windows, not rolling windows.

## Merchant onboarding, profiles and discovery (Dec 11, 2026)

- **Onboarding** (`venmo/merchants.py`) — APPLIED -> UNDER_REVIEW ->
  APPROVED / REJECTED (reason required) state machine. Applying is
  idempotent on the idempotency key, one live application per
  business email, and a rejected merchant may reapply. Category,
  email, tax-id-last-4 and opaque payout-token validation on apply.
- **Business profiles** — display name, description, website and
  logo reference update after onboarding; the public profile never
  exposes the tax identifier or payout token.
- **Commerce discovery** — keyword + category search over APPROVED
  merchants only, exact-name matches ranked first; pending and
  rejected merchants never appear.
- **Checkout gate** — `checkout_eligibility` returns every blocking
  reason until a merchant is APPROVED, so checkout never accepts
  payments for an unreviewed or rejected business.
- REST routes: `POST /v1/merchants`, `.../{id}/review`,
  `.../{id}/decide`, `.../{id}/profile`, `GET .../{id}`,
  `GET .../{id}/checkout-eligibility`, `POST /v1/discovery/search`.
- 10 merchant tests (`tests/test_merchants.py`); full suite 77
  tests passing (Dec 11, 2026).

Updated Dec 14, 2026 for PayPal Backend Engineer, Fraud Protection
(R0139331): merchant fraud-protection rules engine
(`venmo/fraud_protection.py`) — configurable rules/filters, ML-score
thresholds, real-time evaluate decision, rule simulation (changed /
fraud caught / false blocks before enabling), Kafka-shaped decision
events and dashboard counts. 7 new tests; full suite 84 passing.
