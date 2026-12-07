# MVR Screening Record Pipeline

A portfolio project for a **Senior Software Engineer (Ruby/Rails), MVR**
role at Checkr. It builds the system the role owns: the motor-vehicle-record
screening lifecycle — a screening is ordered for a driver, records are
retrieved from external data-provider sources, processed and normalized
into one canonical record, validated for data quality, and delivered in a
customer report.

**All providers, drivers, license numbers, and violations are synthetic
and seeded.** No real DMV, driver, or screening data is used, and nothing
here is a claim about any real person or record. Standard library only at
runtime; pytest for tests.

## Problem statement

Two providers describe the same driver differently: one writes dates as
MM/DD/YYYY, the other as ISO; one says "Suspended", the other "REVOKED";
the same speeding violation arrives twice; one record arrives 9 days late;
one carries a violation code nobody recognizes; one is missing its
violation date entirely. A screening report must still be accurate,
complete, and explainable — so the pipeline normalizes every format into
one canonical record, dedupes repeat sightings, quarantines bad data with
a plain-word reason instead of dropping it silently, retries transient
provider failures, and logs an incident with a root cause when a provider
stays down.

## What it does

- **Providers** (`mvr_records/providers.py`) — two seeded external sources
  (`state-dmv-a`, `state-dmv-b`) with disagreeing formats, duplicate
  sightings, a stale feed, and a transient first-call timeout on provider B.
- **Normalize** (`mvr_records/normalize.py`) — license numbers upper-cased
  and de-spaced, names title-cased, dates parsed from MM/DD/YYYY, ISO, and
  DD-Mon-YYYY, violation codes mapped to canonical categories (SPEEDING /
  DUI / SUSPENSION / ACCIDENT), status words mapped to CLEAR / REVIEW /
  FLAGGED, and a fingerprint (`license|category|date`) as the dedupe key.
- **Validate** (`mvr_records/validate.py`) — license format, name, date of
  birth, known violation code, violation date, and a 7-day stale-feed
  window; failures are quarantined with a reason, never dropped silently.
- **Pipeline** (`mvr_records/pipeline.py`) — an event-driven lifecycle
  (`ORDER_PLACED → RECORDS_RETRIEVED → NORMALIZED → VALIDATED →
  REPORT_READY`) processed through an in-process event queue, mirroring an
  async/event-driven service; provider fetches retry transient failures up
  to 3 attempts, and a provider that stays down is logged as an incident
  with a root cause instead of failing the order silently.
- **Store** (`mvr_records/store.py`) — SQLite with a portable relational
  schema (`orders`, `records`, `quarantine`, `incidents`), the same shape a
  PostgreSQL + ORM deployment would use; dedupe enforced by fingerprint.
- **Report** (`mvr_records/report.py`) — the customer report as text and
  JSON: screening status, records delivered, quarantine list with reasons,
  and incidents with root causes.

## Run it

```bash
python run_pipeline.py                        # 3 seeded orders, text reports
python run_pipeline.py --json                 # same, as JSON
python run_pipeline.py --scenario scenarios/messy-provider.json
python run_pipeline.py --order ORD-1001 --license NY1234567
```

## Tests

```bash
pip install -r requirements.txt
python -m pytest -q
```

43 tests: provider formats and transient failures, normalization and
dedupe fingerprints, validation and quarantine reasons, store dedupe and
round-trips, full-pipeline counts, retry and incident logging, and report
output (text and JSON).

## Seeded demo results (`python run_pipeline.py`)

- ORD-1001, Alice Johnson: 2 raw sightings (one per provider) dedupe to
  **1 delivered record** — SPEEDING on 2024-01-22; status CLEAR;
  0 quarantined, 0 incidents.
- ORD-1002, Bob Martinez: 3 raw records → **1 delivered** (SUSPENSION on
  2023-06-10; the duplicate sighting deduped) and **1 quarantined** (DUI,
  arrived 9 days late — past the 7-day stale window); status FLAGGED.
- ORD-1003, Carol Lee: 0 delivered, **2 quarantined** (violation date
  missing; unknown violation code ZZZ-99).
- Across the 3 orders: 7 raw records fetched, 2 delivered, 3 quarantined,
  0 incidents; provider B's first-call timeout is retried and succeeds.
- A record for a license nobody ordered (FL0000001) is fetched by no order
  and never leaks into any report.

## Honest limits

- The providers are in-process stand-ins, not real DMV feeds: no real
  HTTP client, no real PostgreSQL server, no Kafka or event broker, and no
  Ruby/Rails code — the pipeline is Python, and production Ruby/Rails
  experience is a gap on the author's record (see the application notes).
- The event queue is in-process, not a distributed async system; retries
  are bounded in-process calls, not a real retry/backoff service.
- The stale-feed window (7 days) and the violation-code map are project
  choices for the demo, not Checkr's real rules.
- Synthetic data only; no production system, customer, or incident history
  is claimed.
