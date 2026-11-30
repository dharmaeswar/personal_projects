-- Generated from model FalconTelemetry v1.0.0
-- DO NOT EDIT BY HAND

CREATE TABLE Host (
    host_id TEXT PRIMARY KEY,
    hostname TEXT NOT NULL,
    os TEXT NOT NULL CHECK (os IN ('linux', 'windows', 'macos')),
    sensor_version TEXT
);

CREATE TABLE Detection (
    detection_id TEXT PRIMARY KEY,
    host TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    technique TEXT,
    detected_at TIMESTAMPTZ NOT NULL,
    FOREIGN KEY (host) REFERENCES Host (host_id)
);

CREATE TABLE SensorEvent (
    event_id TEXT PRIMARY KEY,
    host TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('process', 'file', 'network', 'registry')),
    occurred_at TIMESTAMPTZ NOT NULL,
    process_name TEXT,
    FOREIGN KEY (host) REFERENCES Host (host_id)
);
