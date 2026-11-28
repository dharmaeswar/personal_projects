# Venmo Platform Payments Backend

A peer-to-peer payments platform backend in the shape of PayPal Venmo's
Identity & Platform team: user identity and KYC verification levels,
a double-entry ledger, idempotent P2P payments, money requests and
refunds, a Kafka-shaped event bus, a Redis-shaped cache, compliance
screening with a hash-chained audit trail, a REST API, and Terraform
infrastructure as code for the AWS stack.

Built as the role project for the **PayPal — Senior Software Engineer,
Venmo Platform (Req R0137289, San Jose CA)** role.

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
  serves it on 127.0.0.1:8080.
- **Observability** (`venmo/observability.py`) — counters, latency
  samples, structured logs, and a summary view.
- **IaC** (`iac/`) — Terraform for AWS: VPC, ECS Fargate API service,
  Postgres ledger DB, ElastiCache Redis, MSK Kafka, SQS dead-letter
  queue, CloudWatch alarms.

## How to run

```bash
pip install -r requirements.txt   # pytest only (dev)
python3 -m pytest -q              # 46 tests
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

## Honest limits

- Single-process, in-memory stores: no Postgres, Redis, or Kafka broker.
- The API is stdlib `http.server`, not Django/Flask — the route and
  payload shapes mirror a Flask service, but it is not a Flask app.
- Compliance screening uses a synthetic blocked list and velocity rules;
  it is not a sanctions vendor, and no real KYC is performed.
- The Terraform has never been applied; no AWS resources exist.
- Limits are calendar-day / calendar-month windows, not rolling windows.
