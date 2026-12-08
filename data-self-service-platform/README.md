# Data Self-Service Platform

A portfolio project for the **CVS Health — Senior Full Stack Software
Development Engineer (R1118279)** application. It builds the product the
posting describes: an internal self-service application that lets domain
teams onboard client data on their own — upload client files, map them to a
standardized data model in Snowflake, define transformation rules, and get
data-quality checks, LLM-assisted field mapping, and monitoring/incident
handling.

**All data is synthetic and seeded.** No real client, patient, or CVS data
is used, and nothing here describes a real CVS system. The warehouse runs
locally on SQLite as a stand-in for Snowflake; the production DDL in
`selfservice/snowflake.py` is Snowflake SQL and is validated structurally by
the test suite. There is no live Kafka, Okta, New Relic, or Kubernetes
cluster: those integrations are module boundaries and named as honest
limits below.

## Skills used

Only skills Dharma has verified: Python, FastAPI, Pydantic, asyncio,
React, TypeScript, SQL, Snowflake (via the DDL module and the home-health
warehouse project), Kafka (Spring Boot + Kafka event pipelines built at
AMDOCS), Docker, Kubernetes, EKS, Terraform, GitHub Actions, Pytest,
Jupyter/PDF reporting, LLMs/MCP (used in his three roles and hackathons).
This project does **not** claim production React/Redux depth, production
Snowflake administration, production Kafka operation, or a live LLM
deployment — the frontend is a real Vite + React + TypeScript app, the
mapping suggester is a deterministic scorer with the same interface a live
LLM call plugs into, and the README says so wherever the mapping is made.

## Problem statement

Domain teams onboarding client data used to wait on data engineers for
every file: hand-mapping columns to the standard model, hand-writing
transforms, and hand-checking quality. A bad mapping or a bad row loaded
into the warehouse became a wrong report for care teams — and nobody could
tell whether yesterday's load actually ran clean. This project fixes that
with a self-service platform:

- **Self-service ingestion** (`selfservice/ingest.py`) — CSV files are
  parsed, the schema is inferred, rows are staged with source + schema
  version, and malformed rows are reported instead of silently dropped.
- **LLM-assisted mapping** (`selfservice/mapping.py`) — the suggester
  scores each source field against the standard model (name similarity +
  type compatibility + a synonym dictionary) and returns a confidence.
  Guardrails: confidence ≥ 0.80 auto-applies, 0.50–0.79 needs human
  review, below 0.50 stays unmapped, and PII targets are **never**
  auto-applied. An evaluation framework scores suggestions against a
  seeded expert-decision dataset (precision / recall).
- **Validation patterns** — a regex pattern is generated per target field
  (email, phone, ZIP, dates, numbers); failing rows go to quarantine.
- **Transforms** (`selfservice/transforms.py`) — concatenation, pivot,
  conditional logic, and multi-file joins, the exact rule kinds the
  posting lists.
- **Monitoring & incidents** (`selfservice/monitoring.py`) — structured
  JSON logging, alerting, and escalation when an incident is not
  acknowledged inside its severity window.
- **Snowflake DDL** (`selfservice/snowflake.py`) — the CREATE TABLE for
  the standardized model, validated structurally in tests.
- **Frontend** (`frontend/`) — a real React + TypeScript + Vite app:
  upload panel, mapping wizard (accept/reject per suggestion, review
  counts), validation results, and a monitoring dashboard. Vitest tests
  cover the guardrail helpers.

## What it does

- `POST /datasets` — upload a CSV, get back the inferred schema + row count.
- `POST /datasets/{id}/suggest-mappings` — guardrailed mapping suggestions.
- `POST /datasets/{id}/apply-mappings` — apply the accepted mappings.
- `POST /datasets/{id}/transform` — apply concat / pivot / conditional rules.
- `POST /datasets/{id}/join` — multi-file join on a key.
- `POST /datasets/{id}/validate` — data-quality checks; failures quarantine
  rows and open an incident.
- `GET /snowflake/ddl` — the Snowflake DDL for the standard model + validation.
- `GET /monitoring/incidents` (+ acknowledge / resolve) — incident handling.
- `GET /health` — liveness. OpenAPI docs at `/docs`.

## Run it

```bash
# backend (from the project root)
python -m pytest tests -q        # 23 tests
python run_demo.py               # end-to-end demo through the API
uvicorn selfservice.app:app --reload   # API at http://127.0.0.1:8000/docs

# frontend (needs node 18+)
cd frontend && npm install && npm test && npm run build && npm run dev
```

## Honest limits

- No live LLM is called: the mapping suggester is a deterministic scorer
  behind the same interface an LLM prompt would use. Prompt design,
  guardrails, and evaluation are real; the LLM itself is the seam, not a
  claim.
- No live Snowflake, Kafka, Okta, or observability vendor is connected.
  The warehouse is SQLite, the event stream is in-process, auth is a
  documented boundary, and monitoring is an in-memory store with
  structured logs.
- The React frontend is a real Vite app with Vitest tests, but it is a
  portfolio UI, not production Redux Toolkit / Nx monorepo depth — the
  resume says so plainly.
