# Care Coordination Workflow Service

An event-driven care-coordination workflow service built as a portfolio
project for Senior Software Engineer applications in healthcare
technology (first built for Clover Health / Counterpart Health; extended
in Nov 2026 for an HCA Healthcare Senior Software Engineer application —
data-science signal delivery, a data pipeline, and DevOps infrastructure).
It models the core of a care-coordination platform:
care plans, referrals and tasks as a state-machine-driven service, with a
transactional outbox, idempotent event handling, retries with backoff, and
a full audit trail — plus a small HTTP API and a CLI demo.

**All data is synthetic and de-identified.** Patient references are opaque
`PAT-####` IDs; there are no names, dates of birth, MRNs, or real health
records, no network access, and no real clinical data. Nothing here is a
claim about any real company's systems.

## What it does

- **Care plans, referrals, tasks** (`care_coord/service.py`) — each is a
  state machine with enforced transitions (a plan cannot complete while a
  referral or task is still open; a referral cannot jump from requested to
  scheduled). Every mutation writes an audit entry.
- **Transactional outbox** (`care_coord/events.py`) — every write enqueues
  its domain event in the same step as the mutation, so an event can never
  be lost if the process crashes after the write.
- **Idempotent delivery** — the dispatcher records each event's idempotency
  key after a successful handler run and skips keys already seen, so a
  retry or duplicate delivery is a no-op. Combined with at-least-once
  delivery this gives effectively-once processing.
- **Retries with backoff** — a failing handler is retried up to 3 times
  with exponential backoff (0.1s, 0.2s, 0.4s, capped at 5s), then
  dead-lettered (marked delivered so it stops being retried).
- **Idempotent writes** — API/service calls accept a `request_key`; a
  retried client call returns the original result instead of duplicating
  the record.
- **Audit trail** (`care_coord/store.py`) — append-only, actor + action +
  aggregate + detail, queryable per care plan.
- **HTTP API** (`care_coord/api.py`) — stdlib-only `http.server` API:
  create/list/get care plans, transitions for plans/referrals/tasks,
  audit listing, and an outbox drain endpoint.
- **AI-agent assist** (`care_coord/agent_assist.py`) — a deterministic,
  rule-based suggestion engine that plays the AI agent partner: it reads
  a plan's state and proposes next steps (follow up a referral stalled
  7+ days, escalate a blocked task, complete a plan whose work is all
  done, review an on-hold plan with nothing open). Nothing applies on
  its own: every suggestion stays proposed until a human operator
  approves or rejects it, the decision is written to the audit trail,
  and approval applies the change through the normal service methods
  so state machines, outbox events and idempotency still hold.
  Re-suggesting a plan never duplicates an open suggestion.
- **Data-science signal delivery** (`care_coord/signals.py`, added
  Nov 2026 for the HCA Healthcare application) — a scheduled pipeline
  tick computes per-plan signals from the care events and aggregates in
  the store (open referral count, blocked task count, task and referral
  completion ratios, and a coordination risk score a downstream data
  science consumer can threshold on) and delivers each signal to a
  caller-supplied sink. Every attempt is written to a delivery log;
  a failing sink is retried with exponential backoff up to 3 attempts
  and then logged as failed rather than retried forever; delivery is
  idempotent per (signal, plan, window), so re-running the same
  scheduled window delivers nothing twice.
- **Provider-data ETL** (`care_coord/provider_etl.py`, added Dec 2026
  for a Centene Application Development Engineer II application) —
  the application-development / data-engineering side of the service:
  ingests provider directory feeds (normalize, validate, upsert or
  quarantine with named reasons, duplicate-NPI detection), applies
  credentialing feeds for known providers only, records Medicaid
  provider registrations idempotently, and publishes a clean
  active-provider directory export with per-row SHA-256 hashes and a
  payload checksum for downstream transmissions. Every feed run is
  idempotent by `feed_run_id`, every run is written to the audit
  trail, and `quality_report()` exposes totals, program and
  credential mix, and the quarantine issue breakdown. Exposed over
  the API as `POST /provider-feeds`, `GET /provider-directory` and
  `GET /provider-quality`. All provider data is synthetic
  (`PRV-####` ids, seeded 10-digit NPIs); no real provider or PHI
  data, and no claim about any real payer's systems.
- **Container + CI/CD** (`Dockerfile`, `.github/workflows/ci.yml`, added
  Nov 2026) — a `python:3.12-slim` image that smoke-runs the demo at
  build time and serves the API, and a GitHub Actions workflow that
  runs the tests, the demo smoke check, and the container build on
  every change to this folder. The workflow's deploy step is an honest
  placeholder: this is a demo service with no real target environment.
- **CLI demo** (`run_demo.py`) — runs three synthetic patients through
  the full workflow and prints the outcome, then demos agent assist on
  a stalled fourth plan (one suggestion approved, one rejected).

## Forward-deployed implementation toolkit (Dec 2026)

Extended for a Tennr Associate Forward Deployed Engineer application:
`care_coord/implementation.py` models the customer-implementation work
around referral paperwork (all synthetic data):

- **Referral packet completeness** — checks a packet against
  per-specialty required documents (referral order, ECG/imaging,
  insurance card, prior authorization), names what is missing and who
  owns supplying it, and scores readiness before the packet is sent.
- **Workflow discovery** — ranks a customer's manual steps as automation
  candidates by weekly hours weighted by rework, and flags high-rework
  steps to improve *before* automating instead of replicating them.
- **Implementation spec** — renders the living architecture /
  implementation spec (systems, API endpoints, data flows, ranked
  candidates, phased rollout checklist, open questions) an FDE keeps
  current from discovery to go-live.

10 new tests in `tests/test_implementation.py`; 102 tests pass in total.

## How it differs from the other projects in this repo

- `agentic-clinical-assistant` is an AI agent product (RAG + tool-calling
  over care guidance). This project is the workflow platform underneath
  that kind of product: the durable state machine, outbox and audit
  plumbing a coordination service needs.
- `freight-ops-fullstack` is a freight operations app, not healthcare
  workflow.
- `python-backend-api-service` is a generic API scaffold with no domain
  state machines, outbox, or idempotency semantics.

## Run it

```bash
python3 run_demo.py                 # run the demo workflow, print a summary
python3 run_demo.py --serve         # demo, then serve the API on :8000
python3 -m pytest tests/ -q         # 102 tests
docker build -t care-coordination-workflow-service .   # container build
```

Example API flow:

```bash
curl -X POST localhost:8000/care-plans \
  -d '{"patient_ref": "PAT-0001", "title": "Post-discharge follow-up"}'
curl -X POST localhost:8000/care-plans/<id>/transition -d '{"status": "active"}'
curl -X POST localhost:8000/care-plans/<id>/referrals -d '{"specialty": "cardiology"}'
curl -X POST localhost:8000/outbox/process -d '{}'
```

## Layout

```
care_coord/
  models.py    domain models + allowed-transition tables
  store.py     in-memory store: aggregates, outbox, audit, idempotency keys
  events.py    outbox dispatcher: retries, backoff, idempotent delivery
  service.py   workflow service: plans, referrals, tasks, audit, outbox
  api.py       stdlib HTTP API
  signals.py   scheduled data-science signal computation + delivery log
run_demo.py    CLI demo over synthetic de-identified data
Dockerfile     python:3.12-slim image; demo smoke-runs at build time
.github/workflows/ci.yml   CI: tests -> demo smoke check -> docker build
tests/         102 pytest tests (service, events, API, agent assist, signals, implementation)
```

## Tests

102 pytest tests cover: plan/referral/task state machines (valid and
invalid transitions), plan completion blocked by open work, idempotent
writes with the same request key, outbox retries and dead-lettering after
3 attempts, duplicate-delivery skipping, backoff growth, the full
HTTP workflow including 400/404/409 error paths, the agent-assist
suggestion rules, and (added Nov 2026) the signal pipeline: per-plan
signal values and ratios, the risk-score weighting, delivery logging,
same-window idempotency, retry-then-failed logging for a broken sink,
and recovery from a transient sink failure.
