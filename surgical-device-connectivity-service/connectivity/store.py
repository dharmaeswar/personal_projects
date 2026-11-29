"""Relational store for the device-connectivity service (SQLite runtime).

The production target is PostgreSQL (see ``schema.sql`` at the project
root — the same tables, types, and constraints, written as PostgreSQL
DDL). This module runs the identical schema on SQLite so the service and
its tests run anywhere with no external database. Every write that must
be auditable goes through here, including the audit log itself.
"""
import json
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    device_id   TEXT PRIMARY KEY,
    model       TEXT NOT NULL,
    site        TEXT,
    status      TEXT NOT NULL DEFAULT 'registered',
    created_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS device_configs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT NOT NULL REFERENCES devices(device_id),
    version     INTEGER NOT NULL,
    config_json TEXT NOT NULL,
    created_at  INTEGER NOT NULL,
    UNIQUE (device_id, version)
);
CREATE TABLE IF NOT EXISTS telemetry (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id       TEXT NOT NULL REFERENCES devices(device_id),
    metric          TEXT NOT NULL,
    value           REAL NOT NULL,
    recorded_at     INTEGER NOT NULL,
    idempotency_key TEXT
);
-- No UNIQUE on (device_id, idempotency_key): one key covers a whole
-- batch, so a per-row constraint would reject the batch itself.
-- Deduplication is enforced by the pre-check in ingest_telemetry.
CREATE INDEX IF NOT EXISTS idx_telemetry_idempotency
    ON telemetry (device_id, idempotency_key);
CREATE TABLE IF NOT EXISTS device_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT NOT NULL REFERENCES devices(device_id),
    level       TEXT NOT NULL,
    message     TEXT NOT NULL,
    logged_at   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS commands (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT NOT NULL REFERENCES devices(device_id),
    command     TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    status      TEXT NOT NULL DEFAULT 'pending',
    created_at  INTEGER NOT NULL,
    acked_at    INTEGER
);
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    actor       TEXT NOT NULL,
    action      TEXT NOT NULL,
    device_id   TEXT,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at  INTEGER NOT NULL
);
"""


class Store:
    """Thread-safe relational store for devices, configs, telemetry, and logs."""

    def __init__(self, path=":memory:"):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def _now(self):
        return int(time.time())

    def audit(self, actor, action, device_id=None, detail=None):
        with self._lock:
            self._conn.execute(
                "INSERT INTO audit_log (actor, action, device_id, detail_json, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (actor, action, device_id, json.dumps(detail or {}), self._now()),
            )
            self._conn.commit()

    # -- devices ---------------------------------------------------------
    def register_device(self, device_id, model, site=None):
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO devices (device_id, model, site, created_at)"
                " VALUES (?, ?, ?, ?)",
                (device_id, model, site, self._now()),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM devices WHERE device_id = ?", (device_id,)
            ).fetchone()
            return dict(row)

    def get_device(self, device_id):
        row = self._conn.execute(
            "SELECT * FROM devices WHERE device_id = ?", (device_id,)
        ).fetchone()
        return dict(row) if row else None

    def device_count(self):
        row = self._conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()
        return row["n"]

    # -- device configuration (versioned) --------------------------------
    def put_config(self, device_id, config, actor="service"):
        """Store a new config version for a device; returns the version."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS v FROM device_configs"
                " WHERE device_id = ?",
                (device_id,),
            ).fetchone()
            version = row["v"] + 1
            self._conn.execute(
                "INSERT INTO device_configs (device_id, version, config_json, created_at)"
                " VALUES (?, ?, ?, ?)",
                (device_id, version, json.dumps(config), self._now()),
            )
            self._conn.commit()
        self.audit(actor, "config.update", device_id, {"version": version})
        return version

    def get_config(self, device_id, version=None):
        if version is None:
            row = self._conn.execute(
                "SELECT * FROM device_configs WHERE device_id = ?"
                " ORDER BY version DESC LIMIT 1",
                (device_id,),
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT * FROM device_configs WHERE device_id = ? AND version = ?",
                (device_id, version),
            ).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["config"] = json.loads(out.pop("config_json"))
        return out

    def config_history(self, device_id):
        rows = self._conn.execute(
            "SELECT version, created_at FROM device_configs WHERE device_id = ?"
            " ORDER BY version",
            (device_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # -- telemetry (idempotent ingestion) --------------------------------
    def ingest_telemetry(self, device_id, samples, idempotency_key=None):
        """Insert telemetry samples. A repeated idempotency key is a no-op
        (the device retried a batch that already landed). Returns the
        number of rows actually inserted."""
        inserted = 0
        with self._lock:
            if idempotency_key is not None:
                row = self._conn.execute(
                    "SELECT 1 FROM telemetry WHERE device_id = ?"
                    " AND idempotency_key = ? LIMIT 1",
                    (device_id, idempotency_key),
                ).fetchone()
                if row is not None:
                    return 0  # batch already landed: retry, skip it all
            for sample in samples:
                self._conn.execute(
                    "INSERT INTO telemetry (device_id, metric, value, recorded_at,"
                    " idempotency_key) VALUES (?, ?, ?, ?, ?)",
                    (
                        device_id,
                        sample["metric"],
                        float(sample["value"]),
                        int(sample.get("recorded_at", self._now())),
                        idempotency_key,
                    ),
                )
                inserted += 1
            self._conn.commit()
        return inserted

    def telemetry_count(self, device_id=None):
        if device_id:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM telemetry WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        else:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM telemetry").fetchone()
        return row["n"]

    def latest_telemetry(self, device_id, metric, limit=10):
        rows = self._conn.execute(
            "SELECT metric, value, recorded_at FROM telemetry"
            " WHERE device_id = ? AND metric = ? ORDER BY recorded_at DESC LIMIT ?",
            (device_id, metric, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    # -- device logs ------------------------------------------------------
    def ingest_logs(self, device_id, entries):
        with self._lock:
            for entry in entries:
                self._conn.execute(
                    "INSERT INTO device_logs (device_id, level, message, logged_at)"
                    " VALUES (?, ?, ?, ?)",
                    (
                        device_id,
                        entry.get("level", "INFO"),
                        entry["message"],
                        int(entry.get("logged_at", self._now())),
                    ),
                )
            self._conn.commit()
        return len(entries)

    def log_count(self, device_id=None):
        if device_id:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM device_logs WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        else:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM device_logs").fetchone()
        return row["n"]

    # -- bidirectional commands ------------------------------------------
    def enqueue_command(self, device_id, command, payload=None, actor="service"):
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO commands (device_id, command, payload_json, created_at)"
                " VALUES (?, ?, ?, ?)",
                (device_id, command, json.dumps(payload or {}), self._now()),
            )
            self._conn.commit()
            command_id = cur.lastrowid
        self.audit(actor, "command.enqueue", device_id, {"command_id": command_id})
        return command_id

    def pending_commands(self, device_id):
        rows = self._conn.execute(
            "SELECT * FROM commands WHERE device_id = ? AND status = 'pending'"
            " ORDER BY created_at",
            (device_id,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json"))
            out.append(d)
        return out

    def ack_command(self, command_id, device_id):
        with self._lock:
            cur = self._conn.execute(
                "UPDATE commands SET status = 'acked', acked_at = ?"
                " WHERE id = ? AND device_id = ? AND status = 'pending'",
                (self._now(), command_id, device_id),
            )
            self._conn.commit()
            return cur.rowcount == 1

    def audit_entries(self, device_id=None, limit=50):
        if device_id:
            rows = self._conn.execute(
                "SELECT * FROM audit_log WHERE device_id = ? ORDER BY id DESC LIMIT ?",
                (device_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
