# Voice Communications Intelligence API

A Spring Boot 3 REST microservice for Twilio-style Voice and Communications
Intelligence: ingest calls, transcribe them through an AI-service integration,
extract sentiment / topics / summaries, and report speech quality metrics
(word error rate, latency to first byte, voice naturalness).

Built as a role project for a **Twilio Software Development Engineer 3, Voice &
Communications Intelligence** application (Greenhouse 8405803). Java 17,
Spring Boot 3.3.5, JUnit 5 + MockMvc. All data is synthetic demo data; no real
audio, no real provider, and no Twilio affiliation.

## What it does

- **Ingest** (`POST /v1/calls`) — one call: E.164 numbers, duration, language,
  audio codec (PCMU / PCMA / OPUS / G722), sample rate (8000 / 16000 / 48000),
  and the reference transcript (the scripted words the caller said — the demo
  audio stand-in the recogniser is scored against). `X-Idempotency-Key`
  replays return the original call with `200` + `X-Idempotent-Replay: true`
  instead of creating a duplicate.
- **Async pipeline** (`POST /v1/calls/{id}/analyze` → `202`) — the call moves
  RECEIVED → TRANSCRIBING → ANALYZING → READY (or FAILED) off the request
  thread; poll `GET /v1/calls/{id}` for status.
- **AI-service integration** (`aiaas/`) — `AiaasClient` is the seam a real
  provider plugs into (Deepgram, Google Speech-to-Text, an in-house model).
  The demo implementation is deterministic and seeded per call: transcription
  applies a 5–12% word-error rate to the reference script, sentiment and
  topics come from keyword rules, latency to first byte is 140–420 ms
  (wideband codecs faster), voice naturalness is 0.70–0.97 from codec and
  sample rate.
- **Resilience** (`ResilientAiaasClient`) — retry with exponential backoff
  (3 attempts) plus a circuit breaker: 3 consecutive failed calls open it,
  later calls fail fast, and after a 30 s cooldown one probe call decides
  whether it closes or re-opens. Counters feed `GET /v1/metrics`.
- **Live sessions** (`session/`) — `VoiceSessionManager` owns a voice
  session end to end: connect, sequenced segments, heartbeats, reconnection
  that replays only unacknowledged segments, checkpointed crash recovery,
  graceful degradation to text-only mode when the speech model is down, and
  failover to a second region. A reconnect never loses an unacked segment and
  never replays an acked one; after 3 missed heartbeats the session fails.
- **Intelligence** (`GET /v1/calls/{id}/intelligence`) — transcript, sentiment
  score/label, one-line summary, topics (BILLING, COMPLAINT, SCHEDULING,
  COMPLIMENT, TECHNICAL, SUPPORT, GENERAL), WER, latency to first byte,
  voice naturalness. `409` while the call is still processing.
- **Operations** — `GET /v1/health`, `GET /v1/metrics` (calls created /
  processed / failed, idempotent replays), `GET /v1/calls?status=&page=&size=`
  listing, one error shape (`ErrorResponse`) for every failure, and
  validation that rejects bad numbers, codecs, and sample rates with `400`.

## Run it

```bash
./run_tests.sh            # full suite, offline against the local Maven repo
# then, with Maven Central access (or the repo already populated):
mvn -B package -DskipTests && java -jar target/voice-intelligence-api-1.0.0.jar
```

```bash
curl -s localhost:8080/v1/health
curl -s -X POST localhost:8080/v1/calls -H 'Content-Type: application/json' \
  -H 'X-Idempotency-Key: demo-1' \
  -d '{"from":"+17165550100","to":"+17165550101","durationSeconds":120,
       "language":"en-US","audioCodec":"OPUS","sampleRateHz":48000,
       "referenceTranscript":"thank you this was excellent great help wonderful service today"}'
# -> {"id":"CA...","status":"RECEIVED", ...}
curl -s -X POST localhost:8080/v1/calls/CA.../analyze   # -> 202, analysis queued
curl -s localhost:8080/v1/calls/CA.../intelligence
# -> POSITIVE, topics COMPLIMENT + SUPPORT, WER 0.2, latency 149 ms, naturalness 0.94
```

Docker and Kubernetes: `Dockerfile` (multi-stage Maven build + JRE 17 image,
`/v1/health` healthcheck) and `k8s/deployment.yaml` (2 replicas, liveness and
readiness probes on `/v1/health`, CPU/memory requests and limits).

## Tests

**46 tests, all passing** (`./run_tests.sh`, run Dec 9, 2026):

- `SimulatedAiaasClientTest` (7) — transcription keeps most reference words,
  deterministic per call, latency in budget, positive/negative sentiment,
  billing + scheduling topics, naturalness ranking by codec/rate.
- `ResilientAiaasClientTest` (7) — no retry on first-try success, transient
  failures retried then succeed, persistent failure throws after 3 attempts,
  breaker opens after 3 consecutive failures, open breaker fails fast without
  calling the provider, cooldown probe closes / re-opens the breaker.
- `CallProcessingServiceTest` (8) — ingest starts RECEIVED, bad sample rate
  rejected, idempotent replay returns the original call, processing reaches
  READY with intelligence, provider outage marks the call FAILED, unknown id
  404s, re-processing a READY call is a no-op, status filter + paging.
- `CallControllerTest` (10, MockMvc) — create/fetch, 400s for bad codec /
  sample rate / phone number, idempotent replay returns 200 + header,
  404s, analyze → 202 then intelligence available, 409 before READY,
  list + health + metrics.
- `VoiceSessionManagerTest` (14) — session starts CONNECTING on its home
  region, connect moves it ACTIVE, segments are sequenced from 1, ack
  advances the acknowledged position, reconnect replays only unacked
  segments, 4 missed heartbeats fail the session, checkpoint + crash
  recovery replays after the checkpoint only, degrade keeps the call up in
  text-only mode and restore returns full voice, failover moves the session
  to its second region, closed sessions reject new segments.

A live smoke test of the running server (Dec 3, 2026) confirmed the full arc
over real HTTP: health `UP`, ingest → `201`, analyze → `202`, intelligence
`POSITIVE` with WER 0.2 and latency 149 ms, metrics counters correct.

## Honest limits

- No real audio is processed and no real provider is called: the ASR/LLM is a
  seeded simulation, so WER, latency, and naturalness are stand-in numbers,
  not measured from real calls. Swapping in a real provider means replacing
  `SimulatedAiaasClient` only; the retry/breaker wrapper and the service stay
  unchanged.
- Storage is in-memory (`ConcurrentHashMap`): calls disappear on restart. A
  real deployment swaps `InMemoryCallRepository` for a database-backed one.
- No authentication on the API and no TLS: the auth/rate-limit layer from the
  companion Model API Gateway project is the place that would plug in.
- In this sandbox, `mvn package` cannot fetch `maven-jar-plugin` (the egress
  proxy resets Maven's transfers even though curl reaches Central fine), so
  the jar was verified by running the compiled classes directly instead; the
  Dockerfile's plain `mvn package` step assumes normal Central access.
