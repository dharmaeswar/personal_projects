# Healthcare RCM Billing Service

A portfolio project for the **CVS Health — Senior Software Development Engineer (R1094746)** application. It builds the backend the posting describes: a Healthcare Revenue Cycle Management (RCM) and billing platform covering claims processing (EDI 837 submissions, 835 payment posting) and invoicing (patient/provider statements, fee schedules, billing reconciliation), wired through an event-driven messaging bus and deployed with Terraform.

**All data is synthetic and seeded.** Member references are opaque `MBR-######` IDs, masked to their last four characters in every log, statement, and API response. No real patient, claim, or PHI data is used, and nothing here is a claim about any real company's systems.

## Problem statement

A billing platform has to move money correctly and prove it did. A claim goes out as an 837, the payer answers with an 835 remittance, and the two rarely agree: the payer allows less than the billed amount, pays part of it, or denies the claim. The service has to catch every mismatch, never bill the same claim twice, never lose an event, and never show a member's full identifier where it does not belong.

## What it does

- **EDI 837 / 835** (`rcm_billing/edi.py`) — parses and validates claim and remittance records: required fields, member-id format, ISO service dates (no future dates), 5-character procedure codes, positive charges. Every defect is reported at once; a denied remittance line must pay 0 cents.
- **Event bus** (`rcm_billing/bus.py`) — in-process pub/sub with Kafka / Azure Service Bus semantics: topics, at-least-once delivery, idempotency keys (a duplicate delivery is a no-op, so a claim is never double-billed), retries with backoff, and a dead-letter queue for events whose handler keeps failing, with redrive.
- **Reconciliation** (`rcm_billing/reconciliation.py`) — matches 835 payments to 837 claims and classifies each as paid in full, underpaid, or denied; remittances for unknown claims are listed as unmatched instead of crashing the run. The report totals billed, paid, and outstanding amounts and counts exceptions.
- **Invoicing** (`rcm_billing/invoicing.py`) — prices claims off a payer fee schedule (contracted allowed amount per procedure), computes patient responsibility as allowed minus paid, and builds patient/provider statements. A procedure with no fee-schedule entry raises instead of being priced at a guessed rate.
- **PHI handling** (`rcm_billing/phi.py`) — member IDs are masked to their last four characters before any log, statement, or API response; every mutation writes to an append-only audit log (actor, action, entity, timestamp).
- **Observability** (`rcm_billing/observability.py`) — structured JSON log lines with a trace id that follows a request across the bus and the store, the same shape OpenTelemetry gives a .NET service.
- **REST API** (`rcm_billing/api.py`) — standard-library HTTP service: `POST /claims`, `GET /claims/{id}`, `POST /remittances`, `GET /reconciliation`, `POST /statements/{id}`, `GET /health`. Same resources, verbs, and status-code contract as an ASP.NET Core Web API.
- **Terraform** (`infra/main.tf`) — plan-only Azure IaC: resource group, Azure SQL + PostgreSQL Flexible Server, Service Bus namespace with `claim.submitted` / `remittance.posted` topics, Container Apps environment. No credentials, no state backend, nothing applied.

## What is simulated, stated plainly

- The bus is in-process, not a real Kafka cluster or Azure Service Bus namespace; it implements the same delivery, idempotency, retry, and dead-letter semantics the JD asks for.
- The API is Python's standard-library HTTP server, not ASP.NET Core — it mirrors the Web API shape (resources, verbs, status codes) so the same contract can be ported to C#/.NET 8+.
- The clearinghouse acknowledgement that moves a claim from submitted to accepted is simulated by the `claim.submitted` handler.
- Terraform is plan-only; it provisions nothing and holds no credentials.

## Run it

```bash
pip install -r requirements.txt
python run_demo.py          # end-to-end demo: 3 claims, 4 remittances, reconciliation, statement
python -m rcm_billing.api   # API on http://127.0.0.1:8080
pytest -q                   # 48 tests
```

Demo output: billed 63,000 cents, paid 35,000, outstanding 28,000, 2 exceptions (1 underpaid, 1 denied), 1 unmatched remittance.

## Layout

```
rcm_billing/
  models.py          claim / remittance / invoice / fee-schedule models (integer cents)
  edi.py             837 claim + 835 remittance parsing and validation
  bus.py             event bus: topics, idempotency, retries, dead-letter queue
  reconciliation.py  835-to-837 matching, exception classification, report totals
  invoicing.py       fee-schedule pricing, patient-responsibility math, statements
  phi.py             member-id masking + append-only audit log
  observability.py   structured JSON logs with trace ids
  service.py         orchestration: submit claim, post remittance, generate statement
  api.py             stdlib HTTP API (POST /claims, /remittances, /statements, ...)
  store.py           in-memory store
infra/main.tf        Azure IaC (plan-only): SQL, PostgreSQL, Service Bus, Container Apps
run_demo.py          seeded end-to-end demo
tests/               48 pytest tests
```

## JD mapping (CVS Health R1094746)

| JD requirement | Where this project covers it |
|---|---|
| Healthcare RCM: claims (EDI 837/835), invoicing, fee schedules, reconciliation | `edi.py`, `reconciliation.py`, `invoicing.py`, demo data |
| Event-driven pub/sub, Kafka / Azure Service Bus, idempotency, dead-lettering, fault recovery | `bus.py` (topics, idempotency keys, retries, DLQ, redrive) |
| Relational data modeling, transactional boundaries | `models.py` + `store.py`; claim + event written together in `service.submit_claim` |
| Terraform IaC, GitOps deployment shape | `infra/main.tf` (Azure SQL, PostgreSQL, Service Bus, Container Apps) |
| Observability: distributed traces, metrics, health checks | `observability.py` (trace ids, structured logs) + `GET /health` |
| HIPAA-compliant handling: PHI masking, audit trail | `phi.py` (masking, append-only audit log) |
| API specifications, documentation, runbooks | This README + docstrings; API contract documented in `api.py` |
| Automated testing | 48 pytest tests across EDI, bus, reconciliation, invoicing, PHI, API |
| C# / .NET 8+ / ASP.NET Core Web API | **Gap, stated plainly:** the service is Python (stdlib), not C#/.NET. It mirrors the ASP.NET Core Web API shape and the same messaging/IaC/observability patterns, but it is not .NET code and the resume does not claim otherwise. |
