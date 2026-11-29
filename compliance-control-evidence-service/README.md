# Compliance Control Evidence Service

An event-driven Java service for a compliance-technology team: it takes
supervision and trade events off a Kafka-style queue, enforces
entitlement controls, runs market-abuse and supervision checks, and
writes every decision to a hash-chained audit-evidence ledger — the
auditability, traceability, entitlement controls and evidencing a
regulator or internal audit asks for.

Built for the TD Bank — Software Engineer, Compliance Technology
(R_1511685, New York, Nov 2026) application. The JD asks for Java
RESTful services, Kafka and event-based architecture, trade
surveillance and market-abuse monitoring, big-data and AI/analytics
work, data governance, and control evidencing inside a highly regulated
financial-services environment.

**All data is synthetic and seeded.** No real bank, account, trader,
order, or trade is involved, and nothing here is a production
surveillance system.

## Why this is a different project from the ones already in the repo

- `aml-surveillance-data-pipeline` is a batch ETL pipeline that builds
  AML surveillance data models and raises structuring/velocity alerts
  from a file feed. This service is event-driven instead: a queue, a
  per-event decision, entitlement enforcement, and an evidence ledger.
- `trade-surveillance-lakehouse` is the data layer (medallion lakehouse,
  CAT export) for trade surveillance. This service is the control layer
  on top: it decides, denies, and evidences.
- `compliance-model-risk-validator` validates an alert model after the
  fact. This service makes the decisions in the first place.

## What it does

1. **Queue** (`EventQueue`) — an in-memory model of a Kafka topic:
   events publish to a partition keyed by account, each partition keeps
   its own offset, consumers drain in publish order.
2. **Entitlements** (`Entitlements`) — per-trader allowed symbols and a
   per-trader maximum single-event notional. An unentitled event is
   denied before any control runs, and the denial is evidenced.
3. **Control checks** (`ControlChecks`) — four fixed, deterministic
   rules (no ML scorer):
   - `WASH_TRADE` — same account buys and sells the same symbol in
     matched size on the day; fires on the trade that completes the pair.
   - `SPOOFING` — an order of 10,000+ units cancelled within 60 seconds
     with no fill.
   - `NOTIONAL_LIMIT` — a single trade over $5,000,000 notional.
   - `MARKING_CLOSE` — a trade in the last 5 minutes of the session
     priced 2% or more away from the day VWAP for its symbol.
4. **Evidence ledger** (`EvidenceLedger`) — one append-only record per
   event decision (PASS / ALERT / DENIED), each chained to the previous
   record's SHA-256 hash. `verify()` recomputes the chain; any edit to
   an earlier record breaks verification.
5. **REST API** (`RestApi`, JDK HttpServer, no framework) — POST
   `/events` with CSV rows, GET `/evidence`, GET `/report`.
6. **Report** (`ControlService.report`) — the daily supervision summary:
   events, pass / alert / denied counts, alerts by rule, evidence
   records, ledger verification.

## Run it

```sh
./build.sh        # compile, run the 29 tests, run the demo
```

Requires JDK 21 only. No Maven/Gradle, no third-party jars.

## Demo results (seeded data, `data/events_batch.csv` + `data/events_stream.csv`)

15 events: 7 pass, 6 alerts, 2 denied; 15 evidence records; ledger verifies.

- Alerts: 2 wash-trade (E04, S02), 2 spoofing (E02, S04),
  1 notional-limit (E05: 20,000 x $300 = $6,000,000),
  1 marking-the-close (E08: $180 vs day VWAP $150.35, 19.72% away).
- Denied: E06 (TRD-3 not entitled for TSLA), E09 (TRD-2 not entitled
  for MSFT).
- Passes include the near-misses the tests pin down: E07 at $152 is
  only 1.09% from VWAP (inside the 2% band), and E03, the buy side of
  a wash pair, does not alert on its own.

## Tests

29 checks in `src/ControlServiceTest.java` (plain-JDK assertions,
`java -ea`). Every expected value was hand-computed from the seeded
CSVs. The REST check only verifies the server binds on an ephemeral
port: this sandbox blocks loopback TCP, so no HTTP client can connect
here — run the API on a normal machine to exercise POST /events and
GET /evidence for real.

## Honest limits

- The queue is in-memory and single-process: it models Kafka
  partitioning and offsets; it is not a broker, has no durability,
  and no consumer groups.
- The REST API is a JDK HttpServer demo with no auth, no TLS, and no
  persistence; the ledger lives in memory for the run.
- Rules are four fixed thresholds; there is no ML scorer, no
  workflow engine, and no vendor-platform integration (Actimize,
  SMART, Trading Hub).
- NoSQL is not used here: the JD lists SQL and NoSQL, and the
  verified record covers SQL (PostgreSQL, Oracle, PL/SQL); NoSQL is
  not claimed in the resume.
- All events are one seeded business day; the wash-trade and VWAP
  checks run over that day's events.
