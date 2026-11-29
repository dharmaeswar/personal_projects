# Surgical Device Connectivity Service

Backend services and APIs that connect surgical systems in the field
with cloud and enterprise platforms — built for the Intuitive Surgical
Software Engineer (JOB222507) role: device configuration management,
telemetry and log ingestion, bidirectional data delivery, secure
authentication, and versioned REST + gRPC contracts.

## What it does

- **REST API** (`connectivity/service.py`) — versioned `/v1` endpoints
  for device registration, versioned device configuration, telemetry
  and log ingestion, and bidirectional command delivery with
  acknowledgement. Health (`/health`) and metrics (`/metrics`)
  endpoints for observability. Every write is audit-logged.
- **OAuth2 / JWT auth** (`connectivity/auth.py`) — client-credentials
  grant issues short-lived HS256 JWT bearer tokens carrying scopes
  (`devices:read`, `telemetry:write`, ...); each endpoint enforces its
  scope. Tokens support expiry and revocation.
- **WebSocket device channel** (`connectivity/websocket.py`) —
  RFC 6455 handshake and text frames on raw sockets: devices say
  hello, stream telemetry, and receive config updates and commands
  pushed from the cloud, with heartbeat pings.
- **gRPC contract** (`proto/device_connectivity.proto`,
  `connectivity/grpc_contract.py`) — the versioned `DeviceConnectivity`
  service contract (register, config, telemetry/log streaming,
  commands) implemented against the same store as the REST API.
- **Relational store** (`connectivity/store.py`, `schema.sql`) —
  devices, versioned configs, telemetry, logs, commands, and an audit
  log. The DDL in `schema.sql` is PostgreSQL; the runtime runs the
  same schema on SQLite so the service and tests need no database.
- **Retry + failover** (`connectivity/retry.py`) — exponential backoff
  with jitter and failover across endpoints. Retries are safe because
  ingestion is idempotent: a batch re-sent with the same
  `Idempotency-Key` is deduplicated, never double-counted.
- **Deployment** — `Dockerfile` (containerized deployment) and
  `.gitlab-ci.yml` (test stage + Docker build stage).

## Run

```bash
python3 run_service.py --port 8080
python3 run_demo.py        # end-to-end: REST + WebSocket, prints a report
python3 -m pytest -q       # tests
```

## Results of a run (`python3 run_demo.py`)

- Device DV-1042 (da Vinci Xi, Sunnyvale OR-3) registered; config
  stored at versions 1 and 2 (latest: telemetry interval 15 s).
- Telemetry: 4 rows (3 via REST + 1 via WebSocket); a retried batch
  with the same idempotency key inserted 0 rows, 3 duplicates skipped.
- Logs: 1 row. Commands: 1 enqueued, 1 acknowledged.
- Audit entries for DV-1042: 4 (register, 2 config updates, 1 command).
- WebSocket: hello → welcome, telemetry frame → ack.

## Tests

- **32 tests, all passing** (`python3 -m pytest -q`): auth (7), store
  (5), REST service (7), WebSocket (4), retry/failover (5), gRPC
  contract (4).

## Honest limits

- Python standard library only: no Go, no real gRPC transport
  (`grpcio` + generated stubs would be the production step — the
  `.proto` contract and its method implementations are real, the
  runnable transport is REST + WebSocket). No live PostgreSQL here —
  the same schema runs on SQLite; `schema.sql` is the PostgreSQL DDL.
- JWTs are HS256 with a shared secret for this demo; production would
  use RSA-signed tokens from an identity provider.
- All device data is synthetic and seeded; no real surgical system is
  connected. No HIPAA-covered data is handled — the audit log and
  scoped auth are the compliance hooks, not a compliance claim.
