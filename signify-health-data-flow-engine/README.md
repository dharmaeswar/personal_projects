# Signify Health Data-Flow Engine

A portfolio project for the **CVS Health — Software Development
Engineer, Signify Health (R1119269)** application. It builds the
system the posting describes: a data-flow engine that manages
high-volume health data across flat files, streaming systems, and
RESTful APIs, interfaces with Electronic Health Records, and lands
validated records in a SQL store — with queuing, monitoring, and
deployment artifacts to match.

**All data is synthetic and seeded.** No real patients, clinicians,
visits, or CVS/Signify data is used, and nothing here describes a
real company's traffic, systems, or production pipeline.

## Runs locally, without Kafka, a cloud account, or an EHR system

The broker is an in-memory model of Kafka semantics (topics,
partitions keyed by `patient_id`, offsets, consumer groups,
committed offsets, lag, dead-letter queue), SQLite stands in for
Postgres, and the REST feed is a paginated fixture served
in-process. Every module names the real operation it mirrors. It
does **not** pretend a cluster, cloud run, or live EHR integration
happened.

## Problem statement

Health data arrives messy from every direction: visit feeds as flat
files, encounters as a JSONL stream, referrals as a paginated REST
API that fails transiently, and EHR records in mixed units and
vocabularies. Producers re-deliver records, a few rows are just
wrong (missing patient, unknown code, impossible temperature), and
a bad row loaded into the store becomes a wrong answer for care
teams. This engine fixes that with one flow:

- **Ingest** (`dataflow/sources.py`) — CSV and JSONL flat-file
  readers (malformed rows reported with line number and reason,
  never silently dropped) and a paginated REST client with retry
  on transient failures.
- **Stream** (`dataflow/broker.py`) — Kafka-style topic with 3
  partitions keyed by patient id; a consumer group tracks
  committed offsets and lag; a handler failure retries, then the
  record goes to the dead-letter queue with its reason.
- **Validate** (`dataflow/quality.py`) — five named rules
  (patient present, timestamp present, value in range, no
  duplicate record id, code known). Every failure is quarantined
  with the rule that caught it; nothing invalid reaches the store.
- **EHR interface** (`dataflow/ehr.py`) — normalizes encounter,
  vital, and lab records to one canonical schema: Fahrenheit
  vitals convert to Celsius, lab aliases (`HGB`, `A1C`, `LDL`)
  map to canonical codes.
- **Load** (`dataflow/transform.py`) — SQL store (SQLite standing
  in for Postgres) grained by natural key so re-runs are
  idempotent; every load writes a load-log row and a
  reconciliation report (source rows = loaded + quarantined + DLQ).
- **Monitor** (`dataflow/monitoring.py`) — run metrics, log-level
  scan with error-spike detection, and alerts when errors or
  consumer lag cross thresholds.
- **Deploy** (`Dockerfile`, `terraform/main.tf`,
  `k8s/deployment.yaml`) — container image, Terraform, and a
  Kubernetes Deployment manifest for the engine. These are
  declarative demo artifacts: never built against a registry,
  applied to a cloud account, or run on a real cluster.

## Layout

```
dataflow/
  sources.py      flat files + paginated REST client (retry)
  broker.py       Kafka-style topic, consumer groups, DLQ
  quality.py      five validation rules + quarantine
  ehr.py          EHR normalization (units, lab aliases)
  transform.py    SQL store, idempotent load, reconciliation
  monitoring.py   metrics, log scan, alert thresholds
  pipeline.py     ingest -> stream -> validate -> load -> reconcile
data/
  visits.csv      16 seeded visit rows (14 valid, 2 quarantined)
  encounters.jsonl  8 seeded encounters (5 valid, 3 quarantined)
  referrals.json  paginated REST fixture, 6 referrals (5 valid, 1 quarantined)
tests/            pytest suites (broker, sources, EHR, quality, store, monitoring, pipeline)
run_engine.py     CLI; prints the run manifest
Dockerfile  terraform/main.tf  k8s/deployment.yaml
```

## Run it

```bash
pip install -r requirements.txt   # pytest only; runtime is stdlib-only
python3 run_engine.py             # end-to-end demo, prints the run manifest
python3 -m pytest tests/ -q       # 42 tests
```

Demo run: 30 source rows → 24 loaded, 6 quarantined
(1 out-of-range temperature, 1 missing value, 1 duplicate record
id, 1 unknown code, 1 missing patient id, 1 missing timestamp);
the REST feed retried once on an injected transient failure;
reconciliation balances (30 = 24 + 6 + 0); consumer lag ends at 0;
no alerts fire; a re-run loads 0 new rows (idempotent).

## Honest limits

All data is synthetic and seeded; nothing describes real
CVS/Signify, patient, or visit data. The broker is in-memory, not
Kafka; the store is SQLite, not Postgres/Snowflake; the REST API
is simulated in-process, not a real HTTP service; C#/.NET Core is
the role's primary stack and is **not** claimed here — the engine
is Python, the language the posting accepts as similar, with Java
and Spring Boot experience shown in Dharma's work history.
Demonstrated on 30 seeded records, not at production scale. Not
implemented: a live Kafka cluster, a cloud deployment, a real EHR
(FHIR/HL7) integration, or HIPAA certification.

## Skills used

Only skills Dharma has verified: Python, SQL, PyTest, Docker,
Kubernetes, Terraform, EKS, Jenkins, Git, GitHub Actions, Linux,
Bash. Kafka event pipelines were built at AMDOCS (Spring Boot +
Kafka streaming usage events between billing and rating systems).
This project does **not** claim production C#/.NET Core, Kafka,
Azure/AWS/GCP, or EHR integration experience — those parts are
local simulations and declarative manifests written to show how
the system is built and run.
