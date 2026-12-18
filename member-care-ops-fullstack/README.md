# Member Care Ops — Full-Stack Platform

A full-stack member care-operations platform for a health plan: a Python
REST API plus a React (Vite) frontend, with BigQuery-modeled analytics,
Docker images, and Kubernetes manifests. Built as the role project for a
UnitedHealth Group / Optum Software Engineer application (full-stack
Python/JavaScript, Node.js/React, AWS/GCP, BigQuery, Kubernetes, AI
tools) — the stack the posting asks for, end to end.

**Demo project. Synthetic data only. No Optum or UnitedHealth Group
affiliation, no real members, no PHI, and no production system.** All
member names, conditions, and risk scores are invented seed data.

## What it does

Backend (Python standard library only, no web framework):

- Members: create and list (`GET/POST /v1/members`, filter by plan),
  validated (age 0–120, risk score 0–100, plan from an allow-list).
- Care tasks: a state machine — `open → in_progress → completed`, with
  `cancelled` from open or in-progress; completed and cancelled are
  terminal, and illegal moves return 400. (`/v1/members/{id}/care-tasks`,
  `/v1/care-tasks/{id}/start|complete|cancel`.)
- Appointments: book and list per member (`/v1/members/{id}/appointments`),
  with ISO-datetime validation.
- Analytics (`/v1/analytics/*`): member risk bands (low/moderate/high),
  daily completed-task throughput, and overdue open tasks — each query
  written to mirror the BigQuery aggregation it stands in for (see
  `care_ops/analytics.py`). SQLite stands in locally; no GCP account or
  BigQuery call is made.
- `GET /health` liveness probe and `GET /metrics` in Prometheus text
  format (request counts, members, tasks by status).

Frontend (React 18 + Vite, in `frontend/`):

- Member list, risk-band table, throughput and overdue operations panels.
- Per-member care-task board: add a task (type + due date), start /
  complete / cancel it, and see appointments — all through the API.
- The Vite dev server proxies `/v1`, `/health`, and `/metrics` to the
  backend on :8000; the production image serves the built bundle from
  nginx and proxies `/v1/` to the backend Service.

Deployment (`deploy/`):

- Multi-stage Dockerfiles for the backend (Python 3.12-slim) and the
  frontend (Node build, nginx serve).
- Kubernetes manifests: backend and frontend Deployments (2 replicas
  each, probes, resource requests/limits) and Services. No live cluster
  was used; manifests are YAML-validated and reuse the same build and
  test commands run locally.

## Why a new project (no-duplicate check)

Checked the repo first. No existing project is a full-stack Python +
React app with BigQuery-modeled analytics and Kubernetes deployment:

- `freight-ops-fullstack` is Python + plain HTML/JS (no React/Node.js,
  no BigQuery, no Kubernetes) for rail freight, not healthcare.
- `mortgage-servicing-fullstack` is React + Java/Spring Boot (not
  Python) for mortgage servicing.
- `healthcare-payments-ai-service` is a Python backend only (no React
  frontend, no BigQuery analytics, no Kubernetes) for claims denial
  scoring. `care-coordination-workflow-service` is a backend-only
  state-machine service with no frontend or analytics.
- `online-retail-bigquery-data-platform` models BigQuery pipelines for
  retail, with no API or frontend.

## Run it

```bash
python run_service.py        # API on http://127.0.0.1:8000 (seeds 5 demo members)
cd frontend && npm install && npm test && npm run dev   # React app on :5173
python -m pytest -q          # 19 backend tests
```

## Live demo (local run)

1. `GET /v1/analytics/member-risk` — 5 seeded members: 2 low, 1 moderate,
   2 high risk; overall average risk score 53.6.
2. `POST /v1/members/MBR-0001/care-tasks` with
   `{"task_type": "medication-review", "due_date": "2026-12-10"}` — 201,
   task `TSK-0001`, status `open`.
3. `POST /v1/care-tasks/TSK-0001/start`, then `/complete` — status moves
   `open → in_progress → completed`; a direct `open → completed` returns 400.
4. `GET /v1/analytics/throughput?days=7` — the completed task shows on
   today's row; `GET /v1/analytics/overdue` lists open tasks past due.

## Tests

- Backend: 19 pytest tests — store (8), analytics (5), live HTTP
  end-to-end (6). Run: `python -m pytest -q`.
- Frontend: 5 vitest tests — rendering, risk table, task board open,
  API failure, task creation. Run: `cd frontend && npm test`.

## AI-assisted workflow

See `docs/ai-assisted-workflow.md` for how AI coding tools were used to
draft this project, what was reviewed by hand (two real bugs caught:
the double-sent `/metrics` response and the SQLite thread issue), and
how tests prove every change.

## Honest limits

Single-process demo: the store is a local SQLite file, the analytics
mirror BigQuery SQL but run locally, and the Kubernetes manifests were
never applied to a live cluster. The seed members are invented. The
posting also asks for GCP multi-cloud depth and production Kubernetes
scaling; this project models both (BigQuery-mapped queries, manifests
with replicas/probes/limits) but does not claim a production deployment.

## Agent servicing investigations (Dec 17, 2026 update)

`care_ops/servicing.py` adds the internal servicing-tool pattern:
guided investigation playbooks for missing deposits, card declines,
disputed charges, account lockouts and fee questions. Each playbook
lists the evidence an agent must collect before acting, the guided
actions offered once evidence is complete, and an escalation age.
Actions are recorded idempotently by event id in an audit trail, so a
retried agent click never double-applies. Deterministic and
explainable — no model call, synthetic cases only. 7 new tests;
backend suite now 26 passing.

## MCP/A2A agent gateway (Dec 18, 2026 update)

`care_ops/agent_gateway.py` adds the agent-tooling surface for an Elevance
Health Software Engineer application (JR213466): an MCP-style tool registry
(member lookup, guidance search, claim status) with schema validation, an
A2A-style agent card and intent-based task routing, TF-IDF RAG retrieval over
synthetic member guidance (benefits, prior auth, claims, pharmacy, appeals),
and API-gateway controls — per-client rate limiting, TTL response caching,
and call metrics. Deterministic and offline; no live AWS AgentCore, Apigee,
LangGraph, or model API is called or claimed. 9 new tests
(`tests/test_agent_gateway.py`); full backend suite 35 passed.
Run: `python -m care_ops.agent_gateway`.
