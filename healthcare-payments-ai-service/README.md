# Healthcare Payments AI Service

A role project for the **Waystar Software Engineer II (Req R3354)** application:
a full-stack-style healthcare-payments service that ingests claims, scores
denial risk with a predictive model, moves claims through a Kafka-style
event workflow, and generates + evaluates LLM-style claim explanations.

**All data is synthetic and seeded.** No real patients, claims, payers, or
PHI are used, and nothing here is a claim about Waystar's real systems.

## What it does

- **Claim intake** (`payments_ai/claims.py`) — claim model + validation
  (NPI format, place-of-service codes, filing dates, denied-needs-reason).
- **Postgres-modeled store** (`payments_ai/store.py`) — the `claims` table
  with payer/status indexes and per-payer denial rates. The DDL in the
  module is the Postgres schema; SQLite stands in locally because no
  Postgres server is installed here, and every statement names the Postgres
  equivalent it mirrors.
- **Kafka-style event workflow** (`payments_ai/events.py`) — topics
  (`claims.received/scored/explained/adjudicated.v1`), partitions keyed by
  claim id, append-only records, consumer groups with committed offsets,
  and replay. A real deployment swaps this class for a Kafka producer /
  consumer pair with the same topic names and key scheme.
- **Predictive denial-risk scorer** (`payments_ai/scorer.py`) — a
  transparent logistic-style model over documented revenue-cycle drivers
  (missing prior auth, high billed amounts, late filing, coding mismatch,
  place-of-service mismatch). Weights are hand-set from published denial
  drivers, **not fitted to real payer data** — this is a demo model.
  Deterministic: the same claim always scores the same.
- **LLM claim-explanation evaluator** (`payments_ai/explainer.py`) — a
  deterministic, field-grounded explanation generator (no model API call,
  no network) plus the evaluation harness that matters: faithfulness
  (every code/amount/date must come from the claim), coverage of the top
  denial drivers, no invented codes or amounts, and consistency.
- **HTTP API** (`payments_ai/api.py`) — standard-library HTTP service
  standing in for the Spring Boot REST API the JD describes: claim intake
  (`POST /claims`, 201 on create, 422 on bad input), lookup, list by
  status, adjudication, and a GraphQL-style query endpoint
  (`POST /graphql`) for claim-by-id and claims-by-status.
- **Orchestration** (`payments_ai/service.py`) — `process_claim` runs
  intake → persist → score → publish events → explain + evaluate.

## Honest limits (read before judging the stack)

- This is a **Python** implementation of a **Java / Spring Boot** design.
  The API shapes, the Postgres DDL, the Kafka topic/partition model and
  the GraphQL query style all mirror the Java stack the JD names, and the
  README + code say where each mapping lives — but no Java code runs here.
  Java + Spring Boot are on the author's verified record (AMDOCS telecom
  billing services, JUnit-tested); this project demonstrates the service
  design, the event workflow, and the ML/LLM evaluation in runnable code.
- **Vue.js is not used here.** The JD prefers Vue.js on the frontend; the
  author has verified JavaScript/TypeScript experience but no verified
  Vue.js work, so no frontend is claimed and no Vue.js code is faked.
- The scorer's weights are hand-set, not trained on real claims. The
  "LLM" explanation is template-generated, not a model call — by design,
  so the evaluator's faithfulness checks are exact and reproducible.

## Run it

```bash
pip install -r requirements.txt
python -m pytest tests/ -q        # 55 tests
python run_demo.py                # two synthetic claims end to end
python -m payments_ai.api         # (see run_service below)
```

Serve the API (default http://127.0.0.1:8080):

```bash
python -c "from payments_ai.api import run_server; run_server()"
```

```bash
curl -s http://127.0.0.1:8080/health
curl -s -X POST http://127.0.0.1:8080/claims -H 'Content-Type: application/json' -d '{
  "claim_id": "CLM-0001", "member_id": "MBR-100", "provider_npi": "1234567890",
  "payer_id": "PAYER-A", "procedure_code": "27447", "diagnosis_code": "M17.0",
  "place_of_service": "22", "billed_amount": 28450.00,
  "service_date": "2026-11-02", "submitted_date": "2026-11-09",
  "prior_auth": false }'
curl -s -X POST http://127.0.0.1:8080/graphql -H 'Content-Type: application/json' -d '{
  "query": "{ claim(id: \"CLM-0001\") { claim_id denial_risk } }" }'
```

## How it maps to the Waystar JD

| JD asks for | Where it lives here |
|---|---|
| Full-stack product capabilities | REST API + service orchestration + store + events |
| Java, Spring, REST, GraphQL | API shapes mirror Spring Boot; GraphQL-style endpoint; Java/Spring is the author's verified stack (see limits above) |
| Postgres relational models | `claims` table DDL + indexes + denial-rate queries |
| Kafka event-driven workflows | Topics, partitions, consumer-group offsets, replay |
| Predictive ML in production | Denial-risk scorer with documented weights + risk bands |
| GenAI / LLM features + evaluation, monitoring | Explanation generator + evaluator (faithfulness, coverage, consistency) |
| Docker / Kubernetes / Argo / Helm / AWS | Not run here — deployment is out of scope for this demo; the service is a single stateless process with a SQLite file, ready to containerize |
| CI/CD, automated testing | 55 pytest tests; every workflow path covered |
| Secure development, sensitive data | Synthetic data only; validation rejects bad input with 422; no PHI |
