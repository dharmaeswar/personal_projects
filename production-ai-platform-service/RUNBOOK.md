# Production AI Platform Service — runbook

## Service
FastAPI-style RAG service (stdlib HTTP server in `run_server.py`) that
answers pharmacy operations questions from retrieved guidance, with
streaming responses, rate limiting, cost/latency tracking, PHI/PII
guardrails, a background job queue, and metrics/tracing.

## Endpoints
- `POST /ask` — `{"question", "client_id", "model"}`; 200 ok, 403 injection
  refused, 429 rate limited.
- `GET /health` — status `healthy`/`degraded`, error rate, SLO breaches,
  queue counts, cost totals.
- `GET /metrics` — counters, mean latencies, error rate, SLO breaches.

## SLOs
- Error rate below 1%.
- Mean `/ask` latency below 2000 ms.

## Incidents
1. **Error rate above 1%** — check `/metrics` for which counter moved
   (`requests_error` splits into injection blocks, rate limits, and
   no-evidence answers). Injection blocks are expected guardrail behavior,
   not an outage; rate limits mean a client needs a higher bucket.
2. **Latency above 2000 ms** — check the tracer spans: `retrieve` slow
   means the index or corpus grew; `generate` slow means streaming chunk
   budget or model latency. Scale replicas first (HPA target 70% CPU),
   then raise the chunk budget only if truncation is reported.
3. **Eval job failures** — a failed `eval_run` job retries 3 times, then
   lands in the dead-letter list. Read the job record, fix the seeded
   question or the retrieval corpus, and re-submit. Never re-run a failed
   eval silently: the pass rate is the release gate.
4. **PHI/PII in logs** — every question and answer passes through
   `sanitize` before logging. If a redaction is missed, add the pattern
   to `guardrails.py`, add a test, and rotate the affected log store.

## Deploy
- `docker build -t ai-platform-service .` then apply `k8s/deployment.yaml`
  (3 replicas, HPA 3–12 on CPU 70% / memory 80%).
- Terraform in `terraform/` provisions the Azure resource group, container
  registry, and AKS cluster.
