# PBM Claims Adjudication Service

A Spring Boot 3 microservice for pharmacy benefit management (PBM) claim
adjudication, built as a role project for the **Cigna — Software Engineering
Advisor, Bloomington MN (req 26014853)** application. It covers the JD's core
stack: Java, Spring Boot microservices, RESTful APIs, Kafka-style event
streaming, Jenkins CI/CD, Maven, SQL/JDBC-shaped data rules, and HIPAA-safe
handling of PHI — in the PBM domain the JD requires (5 years of experience in
pharmacy benefit management).

All data is synthetic and seeded. No real patient, member, claim, or Cigna
system data is used. Nothing here describes a real Cigna system.

## What it does

- Submit a pharmacy claim (`POST /api/claims`) and get an adjudication
  decision in the same call: `APPROVED` or `DENIED` with the rule that decided it.
- Look a claim up (`GET /api/claims/{claimId}`); unknown ids return 404.
- Adjudication rules, applied in order, first failure deciding the denial:
  1. Member eligible on the fill date (coverage window check).
  2. NDC present in the drug-pricing feed.
  3. Amount equals quantity × unit price (BigDecimal, scale 2).
  4. Quantity ≥ 1 and days supply within 1–90.
- Duplicate claim ids are rejected with HTTP 409 and never adjudicated twice.
- Every submission publishes two events — `CLAIM_RECEIVED` on topic
  `pbm.claims.received` and `CLAIM_ADJUDICATED` on `pbm.claims.adjudicated`,
  keyed by claim id. See "Kafka" below.
- HIPAA handling: logs carry the claim id and decision only, never the member
  id or other PHI; API responses never return the member id; a `maskMemberId`
  helper exposes only the last 4 characters where an id must appear.

## API

| Method | Endpoint | Body | Result |
|---|---|---|---|
| POST | `/api/claims` | `{"claimId","memberId","ndc" (11 digits),"quantity","daysSupply" (1–90),"amount","fillDate"}` | 201 + decision, 400 on bad input, 409 on duplicate id |
| GET | `/api/claims/{claimId}` | — | claim + decision, or 404 |

Error responses share one shape: `{"status","error","details","timestamp"}`.

Example:

```bash
curl -X POST localhost:8080/api/claims \
  -H 'Content-Type: application/json' \
  -d '{"claimId":"C-1","memberId":"M1001","ndc":"00093005301","quantity":30,"daysSupply":30,"amount":126.00,"fillDate":"2026-06-15"}'
# {"claimId":"C-1","ndc":"00093005301","quantity":30,"daysSupply":30,"amount":126.00,
#  "fillDate":"2026-06-15","status":"APPROVED","decisionReason":"All adjudication rules passed"}
```

Seeded data: members M1001, M1002 (covered all of 2026) and M1003 (covered
Mar 1–Sep 30, 2026); NDC prices Metformin 500mg $4.20, Lisinopril 10mg $8.75,
Amoxicillin 250mg $12.50, Atorvastatin 20mg $6.30.

## Kafka

There is no live broker in this repo: the event contract is the
`ClaimEventPublisher` interface, and the shipped implementation records events
in memory so the full suite runs anywhere. The topics (`pbm.claims.received`,
`pbm.claims.adjudicated`), the key (claim id), and the payload shape
(event type, claim id, decision status, timestamp) are the Kafka contract —
swapping in a spring-kafka producer means implementing that one interface and
the service code does not change. The test suite verifies both events fire, in
order, with the right topics and decision status.

## Run it

```bash
./run_tests.sh        # builds and runs the full test suite
mvn spring-boot:run   # starts the service on http://localhost:8080
```

Requires Java 17+ and Maven 3.9+.

## Tests

23 tests, all passing: 9 service tests (approve, each denial rule, duplicate
rejection, event publishing, member-id masking, lookup) and 7 MockMvc
controller tests (201 approved, 409 duplicate, 201 denied, 400 on short NDC,
400 on days supply over 90, 404 unknown claim, member id never in responses),
4 data-quality checker tests and 3 test-summary-report tests (see below).

## What it deliberately does not claim

- **No live Kafka broker, no Spring Security / OAuth 2.0, no MuleSoft, no
  PCF/OpenShift, no NoSQL store, no Cucumber tests.** The JD lists those; this
  project does not implement them, and they are flagged as gaps in the
  application notes. Dharma's Kafka, Spring Security, and OAuth 2.0 experience
  is real work (AMDOCS Spring Boot + Kafka pipelines; see the resume) — the
  event-publisher interface and the PHI handling here are the transferable
  equivalents, not a claim of a production Kafka cluster or an OAuth 2.0
  integration in this repo.
- **No real PBM experience.** Dharma has no PBM-domain job history; the
  eligibility/pricing/340B-style rules here are built from the JD and from his
  pharmacy-claims ETL project, and the PBM-domain gap is flagged in the
  application notes.
- No real member, claim, or pricing data; no Cigna system is contacted.

## QA / testing update (Dec 10, 2026 — Cigna req 26015076-1, Scottsdale AZ)

Extended for the Software Engineering Advisor (Scottsdale) JD, which centers on
manual + automated testing, API testing, SQL database testing and data
modeling:

- `qa/ClaimDataQualityChecker` — database-testing checks over claim batches
  (duplicate claim ids, orphan NDC pricing rows, amount vs quantity x unit
  price, quantity/days-supply ranges, eligibility on fill date), each defect
  root-caused by rule and reported without the member id.
- `qa/TestSummaryReport` — test summary report generator: pass rates by suite
  (smoke, regression, integration, API, UAT), defect list, READY/BLOCKED
  sign-off line.
- `postman/pbm-claims.postman_collection.json` — Postman API-testing
  collection (smoke, duplicate-409 regression, negative-400, lookup) with
  status/body assertions, including "member id is never returned".
- `sql/snowflake_claims_star_schema.sql` — Snowflake-style dimensional model
  (masked dim_member, dim_drug, dim_date, fact_claim) plus three
  database-testing validation queries that must return zero rows.

Still not claimed: Cucumber/Selenium, Zephyr, Splunk/New Relic, SAP Financial /
HANA, DataStage, Cypress and Evinced are JD tools this project does not
implement; they are flagged as gaps in the application notes.

## Benefits enrollment module (Dec 13, 2026 — Unum Software Engineer I, req 836662)

Added for a benefits-enrollment platform role (Columbia, SC). The
`enrollment/` package models that surface in this service's Java/Spring Boot
stack (the JD's C#/.NET stack is not claimed): an employee elects a
disability, life, accident, or critical-illness plan at an employee-only,
employee+spouse, or family tier during a Nov 1-30, 2026 open-enrollment
window. `EnrollmentService` prices the monthly premium from a seeded
synthetic plan catalog (tier multipliers 1.0x/1.8x/2.6x), splits the employer
contribution (e.g. family disability: 10,920c gross, 5,460c employer, 5,460c
employee), rejects elections outside the window, for unknown plans, or with a
non-future effective date, replays idempotency keys instead of
double-electing, and allows cancel only before the effective date. Every
transition writes an append-only event; member references stay masked.
Endpoints: `POST /api/enrollments`, `GET /api/enrollments/{id}`,
`POST /api/enrollments/{id}/cancel`, `GET /api/enrollment-plans`.
Covered by 5 service tests and 4 MockMvc controller tests. All data is
synthetic; nothing here describes a real Unum or Colonial Life system.
