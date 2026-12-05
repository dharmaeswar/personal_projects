# Databricks Metrics & Metadata Platform

A portfolio project for a **Software Development Engineer, Big Data**
role on a Databricks data-and-AI platform team (Zillow Data Insights,
Req P751676-1). It builds the platform's three layers the way the JD
describes them: the platform itself, the trust layer (metrics defined
once + metadata that says what a table contains, who owns it, and
whether it can be trusted), and the experiences on top (reporting,
dashboards, and conversational analytics).

**All data is synthetic and seeded (seed 42).** No real company,
customer, or order data is used, and nothing here is a claim about any
real institution.

## Runs locally, without a Databricks workspace or a Spark cluster

Databricks, Spark, Airflow, and Unity Catalog are not installed here,
so the platform runs locally in pure Python (standard library only).
It does **not** pretend a cluster or cloud run happened. Every module
names the Databricks operation it mirrors, so the same logic maps
one-to-one onto the real platform. `requirements.txt` lists only pytest.

## What it builds

- **Metrics defined once** (`db_platform/metrics.py`) — a registry where
  a metric (name, formula, grain, owner, source tables) is defined a
  single time and resolves identically for a dashboard, an experiment
  readout, or an AI-generated answer. A conflicting redefinition of the
  same name is rejected; bad grains, missing owners, and missing source
  tables are rejected too. Mirrors Unity Catalog metric definitions.
- **Metadata catalog** (`db_platform/metadata.py`) — tables with
  descriptions, owners, tags, PII flags, upstream lineage, and a 0–100
  trust score computed from those facts. Search by keyword or tag,
  upstream/downstream lineage walks, orphan and PII-table checks.
  Mirrors Unity Catalog table metadata and lineage.
- **Cost observability** (`db_platform/cost.py`) — DBU and dollar usage
  by workspace, cluster, and job, with budget alerts, top spenders, and
  idle-cluster detection. Mirrors Databricks cost management and SQL
  warehouse / cluster spend tracking.
- **Golden-path onboarding** (`db_platform/onboarding.py`) — the five
  ordered steps that get a team onto the platform (workspace access,
  catalog grants, cluster policy, first pipeline, first metric), a
  readiness score, and a starter pipeline scaffold as an Airflow-style
  DAG definition (ingest → validate → silver → publish_metrics).
- **Conversational analytics** (`db_platform/assistant.py`) — a
  natural-language-to-metric assistant with guardrails: it refuses
  uncertified metrics and any metric whose source table contains PII,
  and an evaluation harness scores it on a fixed question set so
  quality is measured, not assumed. Mirrors Genie-style AI-assisted
  analytics with evaluation.
- **Platform refresh DAG** (`db_platform/dag.py`) — the Airflow-style DAG
  for the platform's own refresh (validate metrics → sync metadata +
  roll up cost → publish report), with topological ordering, cycle
  detection, retries for transient failures, and resume by run id.

## Run it

```bash
python -m pytest tests -q
python run_platform.py
```

`run_platform.py` builds a demo platform state and writes
`platform_report.txt` and `platform_report.json`.

## Skills used

Only skills Dharma has verified: Python, SQL, PySpark, Databricks,
AWS, Docker, Kubernetes, Terraform, Jenkins, GitLab CI/CD, GitHub
Actions, LLMs, MCP, Pytest. This project does **not** claim production
Databricks workspace administration, production Unity Catalog
governance, or production Airflow operation — those parts are local
models of the same patterns, and the README says so wherever the
mapping is made.
