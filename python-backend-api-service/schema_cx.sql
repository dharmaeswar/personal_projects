-- PostgreSQL schema for the CX telemetry module (payments_api/cx_telemetry.py).
-- The in-memory store mirrors these tables row for row.

CREATE TABLE devices (
    device_id           TEXT PRIMARY KEY,
    model               TEXT NOT NULL,
    site                TEXT NOT NULL,
    software_version    TEXT NOT NULL,
    recommended_version TEXT NOT NULL,
    lifecycle_end_date  DATE NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE telemetry_samples (
    sample_id        BIGSERIAL PRIMARY KEY,
    device_id        TEXT NOT NULL REFERENCES devices (device_id),
    cpu_pct          DOUBLE PRECISION NOT NULL CHECK (cpu_pct BETWEEN 0 AND 100),
    memory_pct       DOUBLE PRECISION NOT NULL CHECK (memory_pct BETWEEN 0 AND 100),
    interface_errors INTEGER NOT NULL CHECK (interface_errors >= 0),
    latency_ms       INTEGER NOT NULL CHECK (latency_ms >= 0),
    config_format    TEXT NOT NULL CHECK (config_format IN ('json', 'yaml')),
    hostname         TEXT,
    recorded_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX telemetry_samples_device_time_idx
    ON telemetry_samples (device_id, recorded_at DESC);

CREATE TABLE automation_actions (
    action_id  BIGSERIAL PRIMARY KEY,
    device_id  TEXT NOT NULL REFERENCES devices (device_id),
    action     TEXT NOT NULL,
    reason     TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'queued',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (device_id, action)
);

-- Latest sample per device, for the fleet health summary.
CREATE VIEW latest_telemetry AS
SELECT DISTINCT ON (device_id) *
FROM telemetry_samples
ORDER BY device_id, recorded_at DESC;
