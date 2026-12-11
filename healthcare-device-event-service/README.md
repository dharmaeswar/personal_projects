# Healthcare Device Event Service

A Spring Boot 3 event-driven microservice for healthcare device telemetry, built as a role
project for the **BD (Becton Dickinson) — Senior Software Engineer, STS, Irvine CA** role
(TalentBrew 100950653632 / Workday R-555171, posted Dec 1, 2026). The JD asks for Java
(Spring Boot) services, React front ends and RESTful APIs, Kafka-style event-driven
microservices, high-volume healthcare data pipelines, AWS deployment, and HL7/FHIR
integration with EHR systems. This project covers the backend side of that stack end to
end: devices register over REST, telemetry flows through a partitioned event bus, HL7 v2
messages are parsed into readings, and readings are served back as FHIR Observations.

**Demo project. Synthetic data only. No real Kafka broker, AWS service, EHR, or patient
data is involved.** The event bus is an in-memory stand-in for a Kafka topic (same
partitioning and at-least-once + idempotent-consumer contract), and the AWS section below
is a deployment mapping, not a live deployment. Nothing here claims production operation
of Kafka, MSK, or an EHR integration.

## Skills used

Only skills Dharma has verified: Java, Spring Boot, REST APIs, JUnit 5, Kafka event
pipelines (built at AMDOCS: Spring Boot + Kafka streaming usage events between billing
and rating systems), AWS (S3, EC2, Lambda), Docker, GitHub Actions, PyTest-style
validation thinking applied to Java tests. React is **not** claimed: the service exposes
the JSON REST API a React front end consumes, but no React code is in this repo.

## What it does

- **Device registry** (`service/DeviceRegistry.java`, `controller/DeviceController.java`)
  — register devices (`POST /api/v1/devices`), list them, fetch one. Duplicate ids return
  HTTP 409; unknown ids return 404.
- **Telemetry ingestion** (`controller/TelemetryController.java`) — `POST
  /api/v1/devices/{id}/telemetry` accepts one reading; `.../telemetry/batch` accepts up
  to 100. Readings are validated (known metric, finite value, plausible range per
  metric), deduplicated by idempotency key, published to the event bus, and stored.
  A replayed key returns `duplicate` instead of a second reading.
- **Event bus** (`service/EventBus.java`) — a partitioned, append-only log with
  consumer-group offsets and a dead-letter queue, modelling a Kafka topic:
  partition = `floorMod(key.hashCode(), partitions)`, so one device's events stay
  ordered on one partition; a record the consumer rejects lands in the DLQ with its
  reason instead of blocking the partition. Configured with 3 partitions
  (`app.kafka.partitions`).
- **Pipeline** (`service/TelemetryPipeline.java`) — validate → dedupe → publish →
  consume → store, with counters for processed, duplicates, rejected, dead-lettered
  and consumer lag, exposed at `GET /api/v1/pipeline/metrics`.
- **HL7 v2 ingest** (`service/Hl7Parser.java`) — parses ORU^R01 messages (MSH / PID /
  OBX segments) at `POST /api/v1/devices/{id}/hl7` (plain text). OBX-3 LOINC codes map
  to metrics (8867-4 heart rate, 8310-5 temperature, 8480-6 / 8462-4 blood pressure,
  2708-6 oxygen saturation); unknown codes are skipped and counted, never silently
  treated as a known metric; a missing MSH, wrong message type, or non-numeric OBX-5
  returns 422.
- **FHIR mapping** (`service/FhirMapper.java`) — each stored reading maps to a FHIR R4
  Observation (LOINC-coded, `Device/{id}` subject, `valueQuantity`), served as a
  Bundle at `GET /api/v1/devices/{id}/readings/fhir`.
- **GraphQL-style portal queries** (`service/PortalGraphQlService.java`,
  `controller/GraphQlController.java`) — `POST /api/v1/graphql` accepts a
  field-selection query such as
  `{ device(id: "PUMP-01") { name readingCount metrics { metric count latestValue } } }`
  and returns only the requested fields in the GraphQL `data`/`errors`
  envelope. Unknown fields are rejected with an error entry, never silently
  ignored. This is a deliberately small subset of GraphQL (one query root,
  scalar selection, one nested `metrics` selection; no variables, fragments
  or mutations) built without a GraphQL library — not a full GraphQL server.
- **Operations** — Spring Actuator health/info, no stack traces in error bodies
  (`controller/GlobalExceptionHandler.java`), validation errors as 400 with per-field
  detail.

## Run

```bash
./run_tests.sh          # full test suite (requires Java 17+ and Maven 3.9+)
mvn spring-boot:run     # serves on http://localhost:8080
```

Example flow:

```bash
curl -X POST localhost:8080/api/v1/devices \
  -H 'Content-Type: application/json' \
  -d '{"deviceId":"PUMP-01","name":"Infusion pump","model":"IP-200","location":"Irvine"}'
curl -X POST localhost:8080/api/v1/devices/PUMP-01/telemetry \
  -H 'Content-Type: application/json' \
  -d '{"metric":"HEART_RATE","value":72,"unit":"/min","idempotencyKey":"r1"}'
curl localhost:8080/api/v1/devices/PUMP-01/readings/fhir
curl localhost:8080/api/v1/pipeline/metrics
```

## Tests

35 tests, all passing (`mvn test`):

- `Hl7ParserTest` (7) — valid ORU parsing, unknown-code skip, missing MSH, wrong
  message type, non-numeric OBX value, empty message, message with no observations.
- `FhirMapperTest` (2) — heart-rate Observation shape (LOINC 8867-4, subject,
  valueQuantity); unmapped metric rejected.
- `EventBusTest` (4) — same-key partition stability and ordering, independent
  consumer-group offsets, lag accounting, poison record to the dead-letter queue.
- `TelemetryPipelineTest` (6) — store + counts, idempotent replay, same key on
  another device, unknown metric and out-of-range rejections, batch per-item outcomes.
- `PortalGraphQlServiceTest` (6) — field selection returns only requested fields,
  nested metrics summary, sorted device list, unknown field rejected, unknown
  device returns null data with an error, malformed queries rejected.
- `TelemetryApiTest` (10, MockMvc) — register/get/duplicate device, telemetry 404,
  ingest + idempotent replay + read-back, 422 on invalid reading, batch counts, HL7
  ingest + FHIR read-back, bad HL7 422, blank device id 400, metrics endpoint.

## AWS deployment mapping (design notes, not a live deployment)

| This service | Production equivalent |
|---|---|
| In-process event bus | Amazon MSK (Kafka) topic `device.telemetry.v1`, 3+ partitions, keyed by device id |
| In-memory device registry / reading store | Amazon RDS (PostgreSQL) or DynamoDB |
| `GET /api/v1/pipeline/metrics` + Actuator health | CloudWatch metrics/alarms, ECS health checks |
| Single jar (`mvn spring-boot:run`) | Docker image on ECS/EKS behind an ALB; React front end calls the same REST API |
| HL7 ingest endpoint | Interface engine / EHR gateway in front of the same endpoint |

## Why this fits the BD STS role

The STS division builds cloud services that connect healthcare systems and devices.
This service is that shape at portfolio scale: Spring Boot REST services, event-driven
microservices with Kafka semantics, high-volume data pipelines with validation,
deduplication and dead-letter handling, HL7/FHIR EHR integration, AWS deployment
thinking, and unit + integration tests with code review in mind.

## Abbott Software Engineer II update (Dec 11, 2026)

Extended for the **Abbott — Software Engineer II (31165025-2, Madison, WI,
Cancer Diagnostics / Digital Engineering and Integrations)** role, whose JD
asks for RESTful and GraphQL APIs and event-driven integrations in Java /
Spring Boot with Kafka, full-stack services on AWS, automated unit and
integration tests, containers and infrastructure as code with GitLab CI/CD.
The GraphQL-style portal query endpoint above was added for this role: the
team owns customer-facing portals for patients, providers and payers, and
field selection is how a portal asks for exactly the device summary it
renders. Angular/TypeScript/RxJS front-end work is **not** claimed — no
front-end code is in this repo; the REST and GraphQL-style APIs are the
backend a portal front end consumes. Synthetic data only; no Abbott system,
patient data or production AWS/Kafka service is involved.
