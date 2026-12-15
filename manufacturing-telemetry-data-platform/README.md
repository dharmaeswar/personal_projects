# Manufacturing Telemetry Data Platform

A Python data platform for additive-manufacturing machine telemetry:
WAAM printers and weld-repair robots stream readings, the platform
abstracts four storage technologies behind one write path, and a
reporting API serves analytics over the stored data.

Built as a portfolio project for a Senior Software Engineer, Data and ML
application (distributed data platform, data technology abstraction and
APIs, analytics/reporting architectures, data modeling, cloud and on-prem
services). All telemetry is synthetic and seeded; nothing here describes
a real factory, machine, or production run.

## Problem statement

A manufacturing platform has to take in fast telemetry from many
machines, keep it in the right store for each access pattern, and answer
questions about it — what ran hot, which machine shook, how a run
performed — without every reader touching raw tables. One store cannot
do all of that well: time-series reads want an append-only log,
configuration wants documents, the latest reading wants a cache, and
runs and jobs want relations.

## What it does

- **Stream** (`telemetry_platform/stream.py`) — a partitioned,
  append-only topic modelled on Kafka: producers publish by machine id,
  consumer groups track their own committed offsets, lag is measurable.
- **Stores** (`telemetry_platform/stores.py`) — one `DataPlatform`
  facade routes each reading to four stores behind a single interface:
  time-series measurements and runs in SQLite (InfluxDB / PostgreSQL
  shape), machine configuration documents in memory (MongoDB shape),
  latest reading per machine in a TTL cache (Redis shape).
- **Analytics** (`telemetry_platform/analytics.py`) — per-machine
  summaries (mean/max temperature, vibration, weld current, layers),
  anomaly flags with plain-language reasons (over-temperature,
  vibration spike, weld current out of band, 3-sigma temperature
  outlier), and a daily report that rolls them up.
- **API** (`telemetry_platform/api.py`) — `get_machine_summary`,
  `list_anomalies`, `get_daily_report`, `latest_reading`, and a JSON
  report export, so dashboards ask the platform instead of the tables.

## Layout

```
telemetry_platform/
  stream.py      partitioned topic, consumer groups, offsets
  stores.py      time-series / document / cache / relational stores
  analytics.py   summaries, anomaly flags, daily report
  api.py         reporting API over the platform
run_demo.py      seeds 720 synthetic readings, streams them, prints report
tests/           10 pytest tests
```

## Run it

```bash
pip install -r requirements.txt
python run_demo.py
pytest -q
```

Demo run (seed 42): 720 readings across 3 machines, 2 seeded events —
an over-temperature reading on WAAM-01 and a vibration spike on
WELD-01 — both found by the anomaly flags in the daily report.

## Honest limits

- Stores are SQLite and in-memory dicts, not a real InfluxDB, MongoDB,
  Redis, or PostgreSQL cluster; the code names the real store each
  abstraction mirrors so the mapping is explicit.
- The stream is in-process, not a Kafka broker: same partition, offset,
  and consumer-group semantics, no network or replication.
- No ROS, robotics, or additive-manufacturing domain claims: the
  telemetry shape (temperature, vibration, weld current, layer) is the
  demo's own model of a print run.
```


## Update for Intel — Software Application Development Engineer, JR028988 (Dec 10, 2026)

The Intel Foundry posting (Hillsboro, OR, hybrid; Bachelor's + 0–1 years or
Master's + 0) asks for full-stack factory-automation applications integrating
with manufacturing execution systems, application/database software releases,
configuration changes in manufacturing systems, secure coding across the SDLC,
and Level 3 end-user support on 24/7 on-call rotations. A factory application
layer (`telemetry_platform/factory_ops.py`, 8 tests in
`tests/test_factory_ops.py`, 18 tests total) was added for it:

- **SPC (Statistical Process Control)** — 3-sigma control limits from an
  in-control baseline, beyond-limits flags, and a run-of-8 drift rule.
- **MES work orders** — idempotent creation, a guarded lifecycle state
  machine (CREATED → RELEASED → IN_PROGRESS → COMPLETED, with ON_HOLD /
  CANCELLED / SCRAPPED), completion quantities that cannot over-report, and
  a status board; every transition records its actor for audit.
- **Configuration changes** — a change ships only with a reason, an approver
  different from the requester, and a rollback value; apply records the
  previous value and a SHA-256 checksum so rollback restores it exactly.
- **Level 3 support** — SEV1/SEV2/SEV3 incidents with SLA timers
  (30 / 120 / 1440 minutes), runbooks per failure kind (MES sync outage, SPC
  alarm storm, config release failure, dashboard down), triage-before-resolve,
  and an on-call summary of open and breached incidents.

Honest limits: this update does **not** claim C#/.NET experience (the posting's
named stack; this project is Python), semiconductor-fab or real MES experience,
or any Intel affiliation. The MES, SPC, and support layers model those
workflows over synthetic local data so every behaviour is testable offline.

## Plant event-fabric extension (Ford — Real-Time Data and Streaming, req 73967)

Added Dec 15, 2026. `telemetry_platform/fabric.py` models a
NATS/JetStream-style plant fabric in memory: subject hierarchy with
`*`/`>` wildcards, append-only stream with retention, durable consumers
with ack/redelivery and lag, publisher authorization with audit trail,
payload data contracts, request/reply latest-equipment-state queries,
freshness/lag metrics, and an edge store-and-forward buffer that
replays in order after a plant network drop (drops counted, never
silent). 9 new tests in `tests/test_fabric.py`; full suite 27 passed.

Honest scope: synthetic in-memory model only — no real NATS/JetStream
server, PLC, OPC UA, or plant system is called, and no production
NATS, industrial-protocol, or on-call experience is claimed.
