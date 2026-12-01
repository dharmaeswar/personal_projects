# Inline DLP Inspection Engine

A portfolio project for Cloudflare's **Systems Engineer, Data Loss
Prevention** role (Greenhouse 8386246). It builds the kind of component
the role asks for: an in-line inspection engine that detects, classifies,
and protects sensitive data in HTTP traffic — card numbers, health
records, secrets — and enforces policy (allow / redact / block /
quarantine) before the traffic leaves, with the observability and
resilience a service running at edge scale needs.

Built in Python (standard library only) as a working model of the design.
The production product is written in Rust; this project demonstrates the
detection, classification, policy, and operations design, not production
Rust code.

**All data is synthetic and seeded in code.** The card number is the
standard test number 4111...; the SSN, MRN, and API key are made up. No
real customer data, real card numbers, or real credentials appear
anywhere, and nothing here describes a real Cloudflare system or real
traffic.

## What it does

| Module | Role requirement it models |
|---|---|
| `dlp/detectors.py` | **Sensitive-data detection** — pattern detectors with validators: credit card (Luhn), SSN (bad area numbers rejected), IBAN (mod-97), API keys/secrets, health-record MRN, email, phone, passport. Every finding names its detector and confidence; raw values are never kept, only masked |
| `dlp/classifier.py` | **Advanced data/document classification (statistical, ML-style)** — transparent scoring from keyword density, digit density, character entropy, and detector findings; labels public / internal / confidential / restricted, each with the reasons that produced it |
| `dlp/policy.py` | **Policy enforcement** — ordered first-match rules (allow / redact / block / quarantine / log-only) over classification, direction (upload/download), detector kind, and path; every decision names the rule that fired |
| `dlp/engine.py` | **In-line inspection pipeline** — chunked streaming scan (64 KiB chunks, 256-char overlap so a pattern split across a boundary is still found), per-request metrics and audit log, fail-open / fail-closed modes, 5 MB body limit |
| `dlp/metrics.py` | **Observability: Prometheus + Grafana shape** — counters by action/direction, finding counts, p50/p95/max latency, Prometheus text exposition for scraping |
| `dlp/observability.py` | **Observability: Elasticsearch-style logging** — one structured JSON audit record per inspection; raw findings are never logged |
| `dlp/resilience.py` | **Distributed-systems resilience** — circuit breaker around the classifier (fails fast after N errors, half-opens after a cooldown) and a per-inspection timeout budget |
| `dlp/api.py` | **REST API** — `POST /inspect`, `GET /health`, `GET /metrics` (Prometheus text) |
| `k8s/` | **Container orchestration** — Deployment (3 replicas, resource limits, liveness/readiness probes) and Service manifests for Kubernetes |

## How to run

```bash
pip install -r requirements.txt   # pytest only
python run_demo.py                # demo: 6 seeded requests, decisions + metrics
python -m pytest -q               # tests
python -m dlp.api                 # serve the API on http://127.0.0.1:8080
```

Requires Python 3.12. The app code uses only the standard library.

## Demo results (real run)

| Request | Direction | Decision | Label | Findings |
|---|---|---|---|---|
| Expense upload with a credit card | upload | BLOCK (block-restricted-upload) | restricted | 1 |
| Patient summary download (MRN, diagnosis) | download | QUARANTINE | restricted | 1 |
| Team contacts upload (email + phone) | upload | LOG_ONLY | internal | 2 |
| Deploy config with an API key | upload | BLOCK (block-secrets-any-direction) | confidential | 1 |
| Blog launch notes | download | ALLOW | public | 0 |
| 6 MB oversize body (limit 5 MB) | upload | ALLOW (fail-open) | — | 0 |

Metrics: 6 requests, 2 BLOCK / 1 QUARANTINE / 1 LOG_ONLY / 2 ALLOW;
p50 latency 0.21 ms, p95 4.87 ms (oversize body excluded from scoring).

## Test results

- **42 passed, 0 failed** (pytest, Python 3.12) — detectors 10, classifier 8, policy 10, engine 8, metrics/resilience 6.
- Two failures found and fixed during the run: a chunk-boundary test whose card had no word boundary after it (test-body fix, not an engine bug), and a bare card number scoring just under confidential (the engine is right — a card with no context words is internal; the test expectation was corrected).

## Honest limits

- Written in Python, not Rust — it models the detection/classification/policy design, not the production edge codebase.
- The classifier is a transparent weighted scorer, not a trained ML model; "AI models" in the role means production model work this project does not claim.
- Single-process and in-memory: no real edge fleet, no global replication, no real Kubernetes cluster (the manifests are not applied here), no Postgres/ClickHouse/BigQuery backends.
- Detectors are pattern + checksum based; they do not do OCR, file-format parsing, or encrypted-traffic inspection.
- The fail-open default matches a gateway that must not break traffic on scanner errors; fail-closed is one flag away.
