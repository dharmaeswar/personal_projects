-- PostgreSQL DDL for the device-connectivity service.
-- The runtime store (connectivity/store.py) runs this same schema on
-- SQLite so the service and its tests run with no external database;
-- in production these tables live in PostgreSQL.
CREATE TABLE IF NOT EXISTS devices (
    device_id   TEXT PRIMARY KEY,
    model       TEXT NOT NULL,
    site        TEXT,
    status      TEXT NOT NULL DEFAULT 'registered',
    created_at  BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS device_configs (
    id          SERIAL PRIMARY KEY,
    device_id   TEXT NOT NULL REFERENCES devices(device_id),
    version     INT NOT NULL,
    config_json JSONB NOT NULL,
    created_at  BIGINT NOT NULL,
    UNIQUE (device_id, version)
);
CREATE INDEX IF NOT EXISTS idx_configs_device
    ON device_configs (device_id, version DESC);
CREATE TABLE IF NOT EXISTS telemetry (
    id              SERIAL PRIMARY KEY,
    device_id       TEXT NOT NULL REFERENCES devices(device_id),
    metric          TEXT NOT NULL,
    value           DOUBLE PRECISION NOT NULL,
    recorded_at     BIGINT NOT NULL,
    idempotency_key TEXT
);
-- No UNIQUE on (device_id, idempotency_key): one key covers a whole
-- batch, so a per-row constraint would reject the batch itself.
-- Deduplication is enforced by the pre-check in ingest_telemetry.
CREATE INDEX IF NOT EXISTS idx_telemetry_idempotency
    ON telemetry (device_id, idempotency_key);
CREATE INDEX IF NOT EXISTS idx_telemetry_device_metric
    ON telemetry (device_id, metric, recorded_at DESC);
CREATE TABLE IF NOT EXISTS device_logs (
    id          SERIAL PRIMARY KEY,
    device_id   TEXT NOT NULL REFERENCES devices(device_id),
    level       TEXT NOT NULL,
    message     TEXT NOT NULL,
    logged_at   BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_device
    ON device_logs (device_id, logged_at DESC);
CREATE TABLE IF NOT EXISTS commands (
    id           SERIAL PRIMARY KEY,
    device_id    TEXT NOT NULL REFERENCES devices(device_id),
    command      TEXT NOT NULL,
    payload_json JSONB NOT NULL DEFAULT '{}',
    status       TEXT NOT NULL DEFAULT 'pending',
    created_at   BIGINT NOT NULL,
    acked_at     BIGINT
);
CREATE INDEX IF NOT EXISTS idx_commands_pending
    ON commands (device_id, status, created_at);
CREATE TABLE IF NOT EXISTS audit_log (
    id          SERIAL PRIMARY KEY,
    actor       TEXT NOT NULL,
    action      TEXT NOT NULL,
    device_id   TEXT,
    detail_json JSONB NOT NULL DEFAULT '{}',
    created_at  BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_device
    ON audit_log (device_id, id DESC);
