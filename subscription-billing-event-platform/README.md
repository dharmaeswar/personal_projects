# Subscription Billing Event Platform

A wholesale subscription billing and distribution service in the shape of
Amazon Fuse: third-party enterprises (partners such as Prime, Music, Video)
offer subscription services through global billing partners, and this
platform provisions entitlements, routes billing events, and bills,
renews, and cancels with idempotent, retry-safe handlers.

## What it models (from the Amazon Fuse posting)

- **Low-latency services** for frontend, middle tier, and backend:
  an in-memory entitlement index answers "does this subscriber have an
  active plan?" in microseconds, with p50/p95 latency tracking.
- **Microservices on AWS primitives**: a DynamoDB-shaped entitlement
  store (partition + sort key, conditional writes, TTL), SNS-shaped
  topics fanning out to SQS-shaped queues (deduplication, FIFO ordering
  per subscriber, dead-letter queue), and Lambda-shaped handlers.
- **Billing and distribution**: partner onboarding with plans, idempotent
  provisioning, charges, renewals, prorated partial periods, dunning,
  and cancellation — replays never double-charge or double-provision.
- **Usage metering and daily bills**: metering events from services are
  ingested idempotently, aggregated per customer per day, and priced
  from a rate card into a daily bill; late usage bumps the bill version
  instead of silently changing a settled total.

## Layout

- `subscription_billing/store.py` — entitlement store (DynamoDB shape)
- `subscription_billing/events.py` — topic/queue event bus (SNS/SQS shape)
- `subscription_billing/billing.py` — partner onboarding + billing handlers
- `subscription_billing/metering.py` — usage metering + daily bill generation
- `subscription_billing/api.py` — low-latency entitlement lookup
- `run_billing.py` — end-to-end demo
- `tests/` — pytest suites for the store, bus, billing, metering, and lookup

## Run

```bash
pip install -r requirements.txt
python -m pytest -q
python run_billing.py
```

Demo output: 2 partners onboarded, 3 subscriptions provisioned,
2 charges, 1 renewal, 1 cancellation, 0 DLQ messages, p95 lookup
under 1 ms, 3 usage events accepted, 1 duplicate replay ignored,
daily bill 2027-01-15 for sub-001 of 2300 minor units (v1). All data
is synthetic and local; nothing here claims production use.

## Accounts/identity + async ingestion update (Dec 16, 2026)

Updated for a backend-leaning full-stack role spanning billing/metering
and accounts/identity (`subscription_billing/accounts.py`): team accounts
with member roles (owner/admin/developer/viewer, last-owner protection),
hashed API tokens with scopes (`usage:write`, `billing:read`, ...;
secrets never stored, revocation supported), and an async queue-backed
usage ingestor (asyncio workers, dedup-id idempotency so redelivery never
double-counts, bounded queue with `QueueFull` backpressure) draining into
the metering collector. 7 new tests (`tests/test_accounts.py`); full suite
41 tests passing. Synthetic and local only.

## CSP spend-visibility update (Dec 17, 2026)
`subscription_billing/spend.py`: allocates cloud-provider cost lines to
teams by usage weight (largest-remainder, totals reconcile exactly),
computes margin vs billed revenue, flags budget overruns. 3 new tests;
full suite 44 passing. Synthetic and local only.

## Creator monetization earnings update (Dec 18, 2026)

Updated for the Twitch — Software Engineer I, Creator Monetization role
(Greenhouse 8986120002 / TW9355, San Francisco CA or Seattle WA): a
creator-earnings module (`subscription_billing/creator_earnings.py`) in
the shape of that team's systems. Monetization events (subscriptions,
ads, bits-style tipping, extensions) split between creator and platform
by program tier (affiliate / partner / plus) in integer minor units with
Decimal half-up rounding — shares always sum to the gross. Events and
payouts are idempotent on their ids, refunds/chargebacks claw back the
creator share exactly once, payouts respect a $50 threshold and a
15-day hold, program eligibility/promotion is gated on followers and
streamed hours, and revenue analytics aggregate earnings by source and
month. 12 new tests (`tests/test_creator_earnings.py`). Synthetic and
local only — not a Twitch/Amazon client, no real money moves.

## Ecommerce & subscription infrastructure update (Dec 21, 2026)

Updated for the eBay — Ecommerce & Subscription Infrastructure Engineer
(Software Engineer II, L23, R0077849, Longmont CO) role: a relational
(SQLite) ecommerce module (`subscription_billing/ecommerce.py`) with
products/orders/order-items/subscriptions tables, server-side pricing,
atomic stock reservation, idempotent order creation, a REST-shaped
dispatcher (`POST/GET /v1/products`, `POST /v1/orders`,
`POST /v1/subscriptions`), and HMAC-signed idempotent webhooks for
subscription renewal/cancellation (replays ignored, bad signatures
rejected). 5 new tests (`tests/test_ecommerce.py`). Synthetic and local
only — not a Shopify/eBay client, no real payments move.
