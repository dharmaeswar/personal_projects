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
