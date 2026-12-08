# Production AI Platform Service

A production AI application service of the kind the OptumRx AI Platform
role builds: a full-stack API that brings RAG and agent capabilities
into production for pharmacy operations, with streaming responses,
rate limiting, cost/latency optimization, PHI/PII guardrails, a managed
background job queue, and observability (logging, metrics, tracing,
runbooks).

No real LLM is called. Retrieval runs over seeded synthetic pharmacy
documents and answers are assembled deterministically from retrieved
snippets, so every run is reproducible offline. A real LLM plugs into
the same `retrieve -> generate -> validate` interfaces.

## What it does

- **Ask path** (`ai_platform/service.py`): sanitize input, block prompt
  injection, enforce a per-client token-bucket rate limit, retrieve the
  top 3 evidence documents, stream the answer in bounded chunks, track
  cost and latency, and write an audit record.
- **Retrieval** (`ai_platform/retrieval.py`): TF-IDF index over 6 seeded
  synthetic pharmacy documents (prior authorization, refill reminders,
  drug interactions, copay assistance, mail-order fulfillment, step
  therapy) with chunking and cited snippets.
- **Guardrails** (`ai_platform/guardrails.py`): PHI/PII redaction (SSN,
  member ID, MRN, phone, email, DOB), prompt-injection detection,
  deny-by-default access control (same-team + MFA for restricted writes),
  and structured audit records.
- **Streaming, rate limiting, cost** (`ai_platform/streaming.py`):
  chunked streaming with a chunk budget and truncation flag (backpressure),
  token-bucket rate limiter, per-model token pricing and a per-client cost
  ledger.
- **Background jobs** (`ai_platform/queue.py`): job queue with retry,
  exponential backoff, and a dead-letter list after 3 failed attempts.
- **Evaluation job**: replays a seeded 6-question regression set and
  scores answers against expected keywords — the automated evaluation and
  regression testing of AI-generated output.
- **Observability** (`ai_platform/observability.py`): counters, latency
  observations, error rate, SLO checks (error rate < 1%, mean ask
  latency < 2000 ms), structured JSON logging, and span tracing.
- **Serving** (`run_server.py`): stdlib HTTP server — `POST /ask`,
  `GET /health`, `GET /metrics`.
- **Deployment**: `Dockerfile`, Kubernetes Deployment + Service + HPA
  (`k8s/deployment.yaml`, 3–12 replicas), Terraform for Azure RG + ACR +
  AKS (`terraform/main.tf`), and `RUNBOOK.md` for incident response.

## Run

```bash
pip install -r requirements.txt   # pytest only; everything else is stdlib
python run_demo.py
python -m pytest -q
python run_server.py   # listens on 127.0.0.1:8080
```

## Results (seeded, reproducible)

- Evaluation job: **6/6 seeded questions pass** (pass rate 1.0) — every
  answer contains its expected keywords and cites retrieved documents.
- Demo run: 4 questions — 3 served with citations and cost tracked, 1
  served with the member ID redacted, 1 prompt-injection attempt refused.
  Health reads `degraded` in the demo only because the refused injection
  counts as an error (1 of 10 requests); the runbook treats injection
  blocks as expected guardrail behavior, not an outage.
- Tests: **57 pytest tests, all passing** — retrieval (8), guardrails
  (11), streaming / rate limiting / cost (12), queue (6), observability
  (9), service + HTTP server (11). Counts are from the test run; see
  `evaluation_report.txt` after running the demo.

## Notes and limits

- **All data is synthetic.** Member IDs, SSNs, and phone numbers in the
  code and tests are invented. No real member or claims data is used.
- Retrieval is TF-IDF over a 6-document corpus, not an embedding model
  or vector database — it shows the RAG serving shape (retrieve, cite,
  stream, audit), not production retrieval quality.
- The rate limiter, queue, and metrics are in-memory: they show the
  production patterns (token bucket, retry + dead-letter, SLO checks),
  not a distributed deployment. Redis / Celery / managed queues and a
  metrics backend are the production replacements.
