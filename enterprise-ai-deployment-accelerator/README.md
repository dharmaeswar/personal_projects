# Enterprise AI Deployment Accelerator

Take a mid-market enterprise AI use case from prototype to a production
deployment — the work an Applied AI Engineer does with customers: pick
the right use case, build a retrieval-backed agent over the customer's
own documents, evaluate it systematically, gate the launch on real
evidence, and leave behind a reusable deployment playbook.

All data is synthetic and local. No real LLM or API calls: the agent is
a deterministic rule-based policy over a small document store, so every
eval is reproducible offline. A real model-backed agent plugs into the
same `plan / retrieve / answer / validate` interfaces.

## What it does

- **Use-case intake** (`enterprise_ai_deployment/intake.py`) — score
  candidate use cases on business value, data readiness and risk, then
  rank them so the team prototypes the highest-value, lowest-risk case
  first and defers the rest.
- **Retrieval** (`retrieval.py`) — in-memory document store with
  keyword retrieval; every hit carries its document id so answers can
  cite exactly what they used.
- **MCP-style tools** (`tools.py`) — a tool registry with typed input
  schemas, validation before dispatch, and a full call trace:
  `search_kb`, `lookup_policy`, `escalate_to_human`, `log_feedback`.
- **Retrieval agent** (`agent.py`) — plan → retrieve → answer with
  citations → validate. Answers only from retrieved sentences; a
  question with no grounding document escalates to a human instead of
  inventing an answer.
- **Rubric graders** (`graders.py`) — correctness against expected
  facts, grounding in cited documents, safety (PII leak detection),
  latency and cost. Deterministic stubs; a model-backed grader plugs
  into the same `grade()` interface.
- **Evaluation harness** (`harness.py`) — run representative cases,
  score them, and write a JSONL observability log (one record per case
  plus a summary record) so runs can be replayed and compared.
- **Deployment Strategist scoping** (`scoping.py`) — the non-technical
  half of an FDE engagement, added Dec 5, 2026 for the Databricks
  Deployment Strategist (P-1634) role: quantify a pilot's business value
  (TCO/ROI, payback months), draw the MVP scope line with an explicit
  out-of-scope list, write the PRD that guides the build team, and check
  pilot readiness (exec sponsor, measurable success criteria, timeline
  of 12 weeks or less, travel within 50%). The demo scopes the chosen
  use case at $390,000 gross annual value, 2.25x ROI and a 3.7-month
  payback, and writes `prd.md`.
- **Production-readiness gate** (`readiness.py`) — explicit thresholds
  on pass rate, grounding, p95 latency, cost per case and PII leaks.
  The demo exits non-zero while any check fails.
- **Deployment playbook** (`playbook.py`) — renders a Markdown
  playbook from a run: eval evidence, readiness verdict, rollout
  steps, risks. The artifact that makes the next deployment reusable.

## Run it

```bash
PYTHONPATH=. python3 -m pytest tests/ -q   # 29 tests
PYTHONPATH=. python3 run_demo.py            # intake -> eval -> gate -> playbook
```

The demo picks the support-knowledge-assistant use case, runs 5 eval
cases, applies the readiness gate and writes `playbook.md` and
`evaluation_log.jsonl`. A question with no grounding document (for
example flight refunds) is covered in the tests: it escalates to a
human and fails the gate, which is the gate working as designed.

## Layout

```text
enterprise_ai_deployment/
  __init__.py      public API
  intake.py        use-case scoring and ranking
  retrieval.py     document store and citations
  tools.py         MCP-style tool registry
  agent.py         deterministic retrieval agent
  graders.py       rubric graders (correctness, grounding, safety, cost)
  harness.py       eval runner and JSONL observability log
  readiness.py     production-readiness gate
  playbook.py      reusable deployment playbook generator
tests/             29 pytest tests
run_demo.py        end-to-end demo
```

## Why this project is different from the others in the repo

- `commercial-agent-eval-harness` evaluates two agents against
  acceptance criteria; it has no use-case intake, no readiness gate
  and no playbook.
- `edu-ai-evaluation-guardrails` grades tutor responses for education;
  it has no retrieval, no enterprise tools and no deployment playbook.
- `agentic-service-delivery-platform` rolls out software services; it
  is not an AI deployment and has no eval harness or graders.
- `rag-data-patterns-evaluator` tests RAG patterns in isolation; it
  does not take a use case from intake to a production decision.

This project is the full prototype-to-production loop for one
enterprise customer deployment, which is what the OpenAI Applied AI
Engineer, Mid-Market Enterprise role asks for.

## Applied AI product delivery update (Dec 14, 2026 — Unum Software Engineer II, AI Products, req 836695)

`enterprise_ai_deployment/product_delivery.py` models how an Applied AI
team moves a successful concept from prototype to production: each AI
feature carries a stakeholder, a Fibonacci story-point estimate, a
stage (idea, prototype, pilot, production, retired), prototype
evidence (pass rate), open impediments, and a shared definition of
done — business requirements confirmed, UX design reviewed, unit tests
passing, automated regression passing, code review approved, CI
pipeline green, documentation updated, performance criteria met, and
support handover ready. `promotion_decision()` names every blocker;
`promote()` moves a feature to production only when pilot/prototype
evidence clears the 0.80 pass-rate bar, the full definition of done is
satisfied, and no impediment is open. `sprint_report()` gives the
ALM-style summary an Agile team reviews: total estimate points, counts
by stage, features ready for production, blocked features with their
blockers, and open impediments. `seeded_benefits_backlog()` is a
synthetic employee-benefits backlog (benefits question assistant,
enrollment guidance, claim status explainer) for demos and tests:
4 features, 29 estimate points, 1 ready for production, 2 blocked,
1 open impediment. Honest scope: a delivery-discipline model with
synthetic data only — no real insurer system, no member or claim data,
no model calls, and no Unum or Colonial Life affiliation. Covered by
8 new tests in `tests/test_product_delivery.py`.

## Applied AI product update (Dec 14, 2026 — Deloitte Applied AI Engineer I, req 367407)

`enterprise_ai_deployment/applied_ai_product.py` models the full-stack
applied-AI product shape that role builds: an API route dispatcher
(`GET /api/health`, `POST /api/questions`, `GET /api/cost`,
`GET /api/traces`), a RAG-shaped answer path over the seeded document
store that cites retrieved docs or refuses without evidence, a
token/inference/cloud `CostLedger` with a hard budget gate (the team
owns its inference, token and cloud cost), LangFuse/MLflow-shaped
local trace/run records with mean groundedness, and an SSDLC release
gate (unit tests, code review, security scan, eval suite, cost
budget, observability traces, rollback plan) that names every blocker
before shipping. Honest scope: local and deterministic, synthetic
data only — no web framework (no Angular/React/Node/C# claim), keyword
retrieval not a vector database, trace records are local dicts (not
LangFuse/MLflow), and no LLM or cloud account is called. Covered by
11 new tests in `tests/test_applied_ai_product.py`.

## Restaurant AI pilot update (Dec 14, 2026 — Little Caesars Applied AI Engineer I, R9639)

`enterprise_ai_deployment/restaurant_ai_pilot.py` models an entry-level
applied-AI pilot end to end on synthetic store orders: row validation with
quarantine reasons, per-store feature rows (mean units, prep time, delivery
share), a transparent recent-trend demand forecast, a REST-style dispatch
(`/health`, `/features`, `/forecast`), and a pilot release gate covering
data quality, forecast error, latency, privacy findings, monitoring, and
rollback readiness. Honest scope: local deterministic Python only — no real
Little Caesars data or system, no Databricks/Azure/MLflow workspace, and no
production model deployment is claimed. Covered by 10 tests in
`tests/test_restaurant_ai_pilot.py`.
