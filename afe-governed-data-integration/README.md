# Forward-Deployed Governed Data Integration for AI Systems

A portfolio project for EY's **Advanced Forward Engineering (AFE) — Data
Engineer, Senior** role: the data-owner toolkit for a delivery pod that
deploys AI-native systems into highly regulated client environments
(tax, finance, risk).

**All data is synthetic and seeded in code.** No real EY, client, tax, or
financial data appears anywhere, and nothing here ran in production or at
any real company.

## The problem

A traditional data-engineering role builds one central platform. A
forward-deployed data engineer does the opposite: they sit inside a
delivery pod, embedded with a strategic customer, and make that customer's
messy legacy data accessible, governed, and production-ready so an AI
system can run safely inside a regulated environment. The same pod must
ingest a Postgres dump, an Oracle extract, and a paginated REST API —
each with its own schema version — enforce data contracts, prove lineage
and access control, catch schema drift before it corrupts a model, and
serve retrieval to the AI system without ever handing it raw restricted
data.

## What it does

| Module | AFE responsibility it covers |
|---|---|
| `afe_data/sources.py` | One adapter interface for Postgres CSV dumps, Oracle pipe-delimited extracts, and a paginated REST API (one retry on transient failure). Every row tagged with source + schema version. |
| `afe_data/contracts.py` | Data contracts: expected schema, freshness SLA, completeness floor, allowed (additive) evolution. Breaking changes rejected before load — the DevOps Specification (DS) data requirements for a deployment template. |
| `afe_data/transform.py` | Explicit, versioned field maps onto one canonical model. Handles the v1 → v2 rename (`pos_id` → `position_id`) and reports unmapped columns instead of dropping them silently. Restricted identifiers (e.g. `tax_id`) are deliberately excluded from the canonical AI-facing model. |
| `afe_data/quality.py` | Quality checks (required fields, numeric ranges, duplicate natural keys, referential checks against the client master list) + schema-drift detection. Bad rows go to quarantine with a reason. |
| `afe_data/governance.py` | Column classification (PII patterns + sampled values), masking (redact / last-4 / hash), role + purpose RBAC with an audit log, and an append-only lineage log tracing every published row to its source, schema version, transform, and contract version. |
| `afe_data/agent_governance.py` | Agent governance for a world of agents: least-privilege access for human and agent identities provisioned from IdP groups (SSO / OAuth), deny by default, agents never read restricted values raw without an explicit grant; retention windows per sensitivity; deletion requests verified store by store with auditor receipts; a continuously-checked evidence pack (classification coverage, access log, lineage completeness, deletion receipts); and a CI policy check that fails changes missing a masking rule, a grant, or dataset backing. |
| `afe_data/retrieval.py` | Governed retrieval for the AI system: TF-IDF ranked search over position documents with citations and per-field sensitivity, plus a point-in-time feature-store snapshot. A deterministic ranker stands in for a live embeddings store (same interface). |
| `afe_data/pipeline.py` | Pod pipeline: ingest → contract → transform → quality → govern → publish into SQLite. Idempotent — a re-run loads zero new rows and appends no duplicate lineage. |

## Updated for Mercury — Senior Data Engineer, Governance and Data Protection focus (Dec 2026)

The `agent_governance.py` module was added for Mercury's Senior Data
Engineer role (Req JR00912, Greenhouse 6275936004), which hires for a
**governance and data protection** focus: least privilege for every person
and agent, classification that drives enforcement automatically, privacy /
retention / deletion evidence for auditors, and lineage tracing any AI or
model decision back to its source. The demo now also provisions a retrieval
agent identity, proves it can read internal data but is denied restricted
values, verifies a deletion receipt across three stores, and runs the
evidence pack and the CI policy check — all passing (see Demo results).
No other module changed behaviour; the original 22 tests still pass, plus
17 new tests in `tests/test_agent_governance.py` (39 total).

## Updated for BlackRock — Associate Data Engineer, Data Office (Dec 2026)

`afe_data/data_office.py` adds an enterprise data-product publishing flow:
ingest CSV / TSV flat files and paginated API-shaped JSON, validate with a
declarative expectation suite (not-null, unique, in-set, range — the
Great-Expectations style of check, implemented directly; this project does
not use that library), partition by date and hash-bucket by id for SQL
analytics pruning, keep restricted datasets segregated by policy label,
and block publication on a failed expectation or an SLA breach while still
emitting lineage and observability metrics. 14 new tests in
`tests/test_data_office.py` (53 total, all passing). Run it with
`python -m afe_data.data_office`. Synthetic data only; no Snowflake,
Databricks, Scala, or streaming system is called or claimed.

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_demo.py                # demo: writes afe_demo.db + prints a JSON summary
python -m pytest -q               # tests
```

Requires Python 3.12. The app code uses only the standard library.

## Demo results (real run)

Two legacy feeds plus a reference API:

- Postgres v2 dump (5 rows): 3 loaded, 2 quarantined (1 missing notional,
  1 duplicate natural key). Drift detected: additive `tax_id` column,
  non-blocking; the v1 → v2 rename is handled by the field map.
- Oracle extract (3 rows): 3 loaded.
- REST API (2 pages): 3 reference rows, 1 retry on the injected transient
  failure on page 2.
- 6 positions published, 6 lineage entries, retrieval top hit for
  "IRS swap position ACME" is the matching position document, 6 feature
  rows in the snapshot.
- Agent governance: the retrieval agent is allowed internal data and
  denied restricted values; the deletion receipt for quarantined P-1004
  is complete across warehouse, feature store and retrieval index; all 4
  evidence checks pass (classification coverage, access decisions logged,
  lineage complete, deletion receipts complete); the CI policy check
  reports 0 violations.
- Tests: 39 passed, 0 failed (`python -m pytest -q`).

## Honest limits

All data is synthetic and seeded (19 seeded rows across the demo feeds),
not production scale. The warehouse is SQLite, not Postgres / Oracle /
Databricks / Snowflake / BigQuery / RedShift (the patterns are named as
their equivalents in the code). The retrieval ranker is TF-IDF, not live
embeddings; the REST API is simulated in-process, not a real HTTP service;
there is no real Kafka / Flink streaming and no Azure Data Factory
orchestration — the pipeline is a local, deterministic stand-in for those
systems. Not implemented: real Airflow/Databricks jobs, streaming
ingestion, or a production feature store.

## Updated for Northwestern Mutual — Software Engineer III, JR-46518 (Dec 2026)

`afe_data/batch_integration.py` adds the enterprise SQL batch pattern the
Institutional Investments role asks for: a staging table, validation with
quarantine (bad rows kept with a reason, never silently dropped), one
set-based stored-procedure-style MERGE upsert into the position table
(stale batches cannot overwrite newer rows), a complex CTE +
window-function reconciliation query (largest position per account, each
account's share of total market value), a covering index verified with
EXPLAIN QUERY PLAN (index search, no table scan), idempotent batch
re-runs, a batch-run audit row, and a CI/CD quality gate that fails
promotion when too much of a batch quarantines. 10 new tests in
`tests/test_batch_integration.py` (63 total, all passing). Run it with
`python -m afe_data.batch_integration`. Honest limits: SQLite stands in
for Microsoft SQL Server — the MERGE/index/plan patterns are named as
their T-SQL equivalents; no SQL Server, Markit EDM, Snowflake, dbt,
React or Streamlit system is called or claimed. Synthetic data only.
