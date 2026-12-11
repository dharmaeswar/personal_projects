# Enterprise Data Platform Framework

Role project for **Franklin Templeton — Software Engineer, Python
(Req 869139, Baltimore, MD)**: the Enterprise Data, Governance &
Integration Platforms Engineering team builds foundational data, API,
integration and application platforms in Python and AWS. This project
is that platform surface, at local scale: a reusable Python framework
for configurable data ingestion, transformation, orchestration and
delivery, with a Data Lake, an event bus, data-quality gates and an
SDK + HTTP API — the exact surface the posting asks for.

**All data is synthetic and seeded. No AWS services are actually
called, no network calls, no credentials.** The lake is local JSONL
files, the "S3 / Glue / Step Functions / EventBridge" pieces are
local stand-ins that name the AWS service they mirror, and the README
says so wherever the mapping is made. Standard library only.

## Intuit update (Dec 10, 2026) — Software Engineer 2, Data Platform (Data Capabilities, Mountain View / San Diego)

Updated for **Intuit — Software Engineer 2, Data Platform**: the Data
Capabilities team builds real-time data web services on Kubernetes,
Kafka, DynamoDB, S3 and Spring Boot, giving a unified customer view
across Intuit products with strong testing, CI/CD, performance and
reliability practices. The new `data_platform/realtime_service.py`
module is that service surface at local scale, and
`run_realtime_demo.py` runs it end to end:

- **`PartitionedLog`** — Kafka-style partitioned append-only log:
  keyed routing (same customer, same partition, in order),
  per-partition offsets, consumer groups with committed offsets and
  lag, and idempotent-producer de-duplication by event id.
- **`KeyValueStore`** — DynamoDB-style partition/sort-key store with
  conditional writes (optimistic-locking versions), TTL expiry and
  partition queries.
- **`ObjectStore`** — S3-style bucket/key store with prefix listing
  and versioning, used as the raw-event archive.
- **`UnifiedCustomerView`** — product events (tax / accounting /
  credit) stream in through the log, a consumer materializes one
  profile per customer, raw events archive to the object store, and
  reads are served with freshness-SLA checks, p50/p95 read-latency
  monitoring, consumer-lag reporting and alerts for on-call triage.

Honest limits: no real Kafka, DynamoDB, S3, Kubernetes or Spring Boot
service is run here — those pieces are local stand-ins that name the
service they mirror, as with the rest of this project. Kafka event
pipelines and Spring Boot were built at AMDOCS; Kubernetes, EKS,
Terraform and AWS (S3, EC2, Lambda) are verified skills. This update
does not claim production DynamoDB or EMR operation. 14 new tests in
`tests/test_realtime_service.py` (86 passing in the full suite).

## American Express update (Dec 8, 2026) — Senior Data Engineer, AI & Intelligent Payment Platforms (Req 26013159, Phoenix AZ / Palo Alto CA)

Updated for **American Express — Senior Data Engineer, AI & Intelligent
Payment Platforms**: the posting asks for highly scalable, resilient,
low-latency data platforms for payment workloads, real-time streaming
pipelines, AI-ready architectures for ML / Generative AI / real-time
intelligence, LLMs, RAG, embeddings, vector search and AI agents,
microservices and event-driven architectures, cloud-native delivery with
CI/CD and observability, and Responsible AI governance (privacy,
security, explainability, model evaluation, controls). The new
`data_platform/ai_payments.py` module is that AI-ready payment platform,
and `run_ai_payments_demo.py` runs it end to end:

- **Streaming payment events** — 200 seeded synthetic authorization
  events (card, merchant category, amount, currency, channel, country,
  risk score) flow through validation into the platform; 196 valid, 4
  quarantined (negative amount, missing card id, duplicate auth id,
  future timestamp) — quarantined, never dropped silently.
- **AI-ready feature marts** — per-card 24h features in SQLite
  (`dim_card`, `fact_auth`, `card_features_24h`): transaction count,
  total spend, average amount, distinct merchant categories,
  cross-border share, max amount. Every feature row carries
  `source_event_count` and `transform_version` so a model consumer can
  trace any feature back to the events and code that produced it.
- **Embeddings + vector search (RAG retrieval)** — a deterministic
  hashed-embedding vector index over 8 seeded payment-product docs
  (tokenization, real-time auth, fraud signals, chargebacks,
  installments, rewards, contactless, cross-border). `retrieve` returns
  the top-3 docs by cosine similarity.
- **Retrieval evaluation (LLMOps)** — a 6-question seeded harness
  reports recall@3 = 1.0 and MRR = 0.8889 for the local index.
- **Responsible AI governance** — a PII scan flags a planted payload
  carrying a full 16-digit card number, masks it as `<PAN-REDACTED>`,
  and reports it; the governance record also covers quarantine reasons,
  retrieval metrics, and explainability coverage.
- **CI/CD** — the Jenkinsfile runs the full suite and the AI payments
  demo and archives `ai_payments_outputs/`.

Run it: `python run_ai_payments_demo.py` — 200 events, 196 valid, 4
quarantined, 40 cards in the feature mart, recall@3 1.0, MRR 0.8889,
1 PAN finding. Tests: `tests/test_ai_payments.py` (16 tests; full suite
72 tests pass).

Honest limits, stated plainly: no real American Express system, card,
merchant, or transaction data is used; the stream, docs, and questions
are synthetic. The vector index is a deterministic hashed embedding in
pure Python — not a real vector database, embedding model, or LLM.
No Kafka, Spark, Cassandra, Elasticsearch, Couchbase, or Redis is run
here; the streaming and storage patterns are local models of them.
NoSQL experience is a gap in the author's record (see the package
NOTES.md) and is not claimed by this project.

## IQVIA update (Dec 8, 2026) — Software/Data Architect 2 (R1559809, Durham NC)

Updated for **IQVIA — Software/Data Architect 2, IQVIA Laboratories,
Durham NC (hybrid)**: the posting asks for architectural leadership
over enterprise data platforms, proof-of-concept solutions, LTMS and
LabMatrix integrations, standardized data models, data marts, ETL/ELT
patterns, reporting structures, CI/CD (SourceTree, Jenkins, MavenMate),
system/regression/UAT testing, and data lineage, traceability,
governance, and auditability within regulated systems. The new
`data_platform/lab.py` module is that laboratory data platform, and
`run_lab_demo.py` provisions the proof-of-concept environment:

- **Lab integrations** — two source adapters behind one canonical
  model: LTMS-shaped flat rows and LabMatrix-shaped nested panel rows,
  both mapped to one `LabResult` (result id, specimen id, test code,
  value, unit, collection date, source system). Seeded synthetic data:
  24 specimens, 40 LTMS rows + 36 LabMatrix rows.
- **Standardized data model + marts** — `dim_specimen` and
  `fact_lab_result` in SQLite, with an 8-test catalog (ALT, AST,
  CREAT, GLUC, HGB, PLT, WBC, BILI) carrying reference ranges and an
  out-of-range flag on every fact row.
- **ETL and ELT patterns** — the same marts are built twice: ETL
  (transform in Python, then load) and ELT (raw rows staged, then
  transformed with SQL). The demo proves the two builds are identical.
- **Quarantine, not silent drops** — 4 planted faults are caught and
  logged: a negative result value, a missing specimen id, a duplicate
  result id, and an unknown test code. 72 of 76 rows load; 4 quarantine.
- **Lineage + auditability** — every run writes `lab_outputs/lineage.json`
  (sources, steps, targets, row counts) and an append-only
  `lab_outputs/audit.jsonl` (seed, ingest, mart build, reconcile).
- **Reconciliation** — Python aggregates vs SQL aggregates per test
  code on every run; this run reports 0 mismatches.
- **CI/CD** — `Jenkinsfile` at the project root runs the tests and the
  demo and archives the lineage artifacts. SourceTree (a Git client)
  and MavenMate (a Salesforce deployment tool) are not installed or
  driven here; the Jenkinsfile models the CI step the posting names.

Run it: `python run_lab_demo.py` — 72 valid results, 4 quarantined,
0 reconciliation mismatches, ETL marts == ELT marts. Tests:
`tests/test_lab.py` (16 tests; full suite 56 tests pass).

Honest limits, stated plainly: LTMS and LabMatrix are IQVIA laboratory
systems named in the posting; the adapters model their integration
patterns only. No real IQVIA system, specimen, or patient data is used,
nothing here ran in production, and the project does not configure
Salesforce objects, workflows, or approval processes — that
configuration bullet in the posting is a Salesforce-flavoured duty
with no matching experience on record (see the package NOTES.md gap).

## Abbott update (Dec 5, 2026) — Commercial Data Engineer (Req 31166487)

Updated for **Abbott — Commercial Data Engineer, Maple Grove MN /
Austin TX (Electrophysiology division)**: the posting asks for
enterprise data architecture, integration frameworks, data governance
and Data Lifecycle Management (data quality, stewardship, retention,
auditing, validation, change control) over commercial data assets,
plus platform administration (Microsoft Fabric, Azure Data Factory,
Azure SQL Server). The new `data_platform/lifecycle.py` module is
that governance layer, and `run_lifecycle.py` demos it over synthetic
commercial territory-sales data (84 rows ingested, 20 written to
silver after dedupe, 2 quarantined by the quality gate):

- **Retention** — per-dataset `RetentionPolicy` (retain / archive /
  delete-candidate by partition age); a legal hold blocks both archive
  and delete. Mirrors Fabric retention and Purview retention labels.
- **Stewardship** — one named steward per dataset; only the steward
  can approve a change. Unowned datasets have no approver.
- **Audit** — append-only `AuditLog`: every policy set, proposal,
  approval and application is recorded with actor and timestamp.
- **Change control** — `ChangeControl` moves a change proposed ->
  approved -> applied; applying an unapproved change, or applying
  twice, raises. The demo refuses a non-steward approval, then the
  steward approves and the change applies.
- **Lifecycle report** — one row per dataset (retention action,
  steward, pending changes); a dataset with no policy is reported
  as `no_policy` so the gap is visible, not silently retained.

## Microsoft Fabric mapping (what each piece stands in for)

| Local piece | Fabric / Azure service it mirrors |
|---|---|
| `DataLake` zones + manifest | Fabric OneLake + lakehouse |
| `Pipeline` retries + run records | Azure Data Factory pipelines |
| `lifecycle.py` retention / stewardship / audit | Fabric governance + Purview |
| `query` filter | Azure SQL / Fabric SQL endpoint (subset: equality filters) |
| `quality.py` gates + quarantine | Fabric data-quality rules |
| `service.py` HTTP API | Fabric / Azure-hosted platform service |

Honest limits, stated plainly: Fabric, Azure Data Factory, Azure SQL
Server, Power BI and Azure itself are not installed or called here —
the project runs locally in Python and models their patterns. It does
not claim production Fabric, ADF, or Azure SQL experience. Power BI
is not used in this project.

## The problem

Enterprise data teams need one governed place to build pipelines, not
a new script per dataset: configurable ingestion from files or APIs,
shared transform steps, quality gates that quarantine bad rows instead
of dropping them silently, a lake with bronze/silver/gold zones and
lineage, events when runs complete or fail, and an SDK + API so other
teams can adopt the platform without copying code.

## What it does

- **Connectors** (`data_platform/connectors.py`) — `FileConnector`
  (CSV / JSONL, mirrors an S3 object read) and `ApiConnector`
  (paginated callable, mirrors a vendor REST extract), behind a
  name-based `ConnectorRegistry` so pipeline configs refer to sources
  by name.
- **Transforms** (`data_platform/transforms.py`) — a decorator-based
  registry of named, testable steps (`cast_types`, `add_column`,
  `filter_rows`, `dedupe`, `drop_nulls`, `rename_columns`) applied in
  config order. New transforms ship as library code, not pipeline
  edits.
- **Data Lake** (`data_platform/lake.py`) — bronze / silver / gold
  zones with partitioned JSONL files, a versioned manifest per dataset
  (mirrors S3 + Glue catalog) and a lineage log tying each write to
  its pipeline run (mirrors Lake Formation governance).
- **Quality gates** (`data_platform/quality.py`) — `not_null`,
  `completeness`, `range`, `allowed_values`, `uniqueness` checks.
  Failed rows go to a `_quarantine` dataset with the failing checks
  attached; nothing is dropped silently.
- **Orchestration** (`data_platform/pipeline.py`) — config-driven
  runs: ingest → bronze landing → transforms → quality gate →
  silver write → event publish, with a retry policy for transient
  failures (mirrors Step Functions), and a run record with row
  counts and status.
- **Event bus** (`data_platform/events.py`) — publish / subscribe /
  replay with a durable JSONL log (mirrors EventBridge + Kinesis).
  A failing subscriber never blocks the publisher.
- **SDK** (`data_platform/sdk.py`) — `DataPlatform`: register sources,
  define and run pipelines, ingest, equality-filtered `query` over a
  lake dataset (Athena-style), list datasets, replay events.
- **HTTP service** (`data_platform/service.py`) — `GET /health`,
  `/datasets`, `/datasets/<name>`, `/events`, `POST /pipelines/run`.

## AWS mapping (what each piece stands in for)

| Local piece | AWS service it mirrors |
|---|---|
| `DataLake` zones + manifest | S3 + Glue Data Catalog |
| Lineage log | Lake Formation governance |
| `Pipeline` retries + run records | Step Functions |
| `EventBus` topics + log | EventBridge + Kinesis |
| `query` filter | Athena (subset: equality filters, not SQL) |
| `FileConnector` / `ApiConnector` | S3 reads / Glue jobs / API extracts |
| `service.py` HTTP API | ECS/EKS-hosted platform service |
| GitLab CI/CD + Terraform | delivery automation (config files, not claimed as run here) |

Honest limits, stated plainly: no Spark/EMR execution (transforms run
in-process on pandas-free stdlib code), no DynamoDB/OpenSearch/Bedrock
integrations, no production observability stack. The patterns are the
ones the posting's platform uses; the scale is local.

## Demo

```bash
python run_demo.py
```

Runs the `fund-holdings-daily` pipeline on 120 seeded synthetic fund
holdings (123 rows with 2 planted defects): 123 ingested, 24 written
to silver after dedupe, 2 quarantined (negative quantity, zero price).

## Tests

```bash
python -m pytest -q tests/   # 40 tests
```

Covers connectors (CSV/JSONL/pagination/errors), every transform,
lake versioning and lineage, quality quarantine, event publish /
subscribe / replay, pipeline end-to-end plus retry-then-fail, the SDK
and the HTTP service (health, datasets, events, pipeline run), and
the lifecycle module: retention windows and legal holds, stewardship
and non-steward approval refusal, append-only audit sequencing, and
the full change-control path (propose -> approve -> apply) plus its
rejections and the lifecycle report.

```bash
python run_lifecycle.py   # commercial-sales pipeline + lifecycle demo
```

Runs the `commercial-sales-daily` pipeline on 80 seeded synthetic
territory-sales rows (84 with 4 planted defects): 84 ingested, 20
written to silver after dedupe, 2 quarantined (negative units, zero
revenue); then retention actions (400-day partition -> archive,
3000-day -> delete_candidate), a refused non-steward approval, a
steward-approved and applied change (CHG-101, add channel column),
and a 4-entry audit log.

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, Databricks,
AWS (S3, Lambda, Glue, EMR, ECS/EKS, EventBridge, Kinesis, Step
Functions), Docker, Kubernetes, Terraform, Git, GitLab CI/CD,
PyTest, Jupyter. Terraform and GitLab CI/CD appear as the delivery
pattern the pipeline config supports; no Terraform plan is executed
here and none is claimed.
