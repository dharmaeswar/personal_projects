"""Controller telemetry ingestion and storage.

Readings arrive from BAS controllers (temperature, humidity, CO2, damper
position, comms heartbeat). Each reading is range-checked before it is
stored in SQLite; bad readings are rejected with a plain-language reason
instead of polluting the store. The latest reading per controller is kept
in memory for the control loop and the alarm checks.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

TEMP_RANGE_C = (-10.0, 50.0)
HUMIDITY_RANGE_PCT = (0.0, 100.0)
CO2_RANGE_PPM = (300, 5000)
DAMPER_RANGE_PCT = (0.0, 100.0)

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    temp_c REAL NOT NULL,
    humidity_pct REAL NOT NULL,
    co2_ppm INTEGER NOT NULL,
    damper_pct REAL NOT NULL,
    firmware_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_readings_zone_ts ON readings (zone_id, ts);
"""


@dataclass
class Reading:
    zone_id: str
    ts: str
    temp_c: float
    humidity_pct: float
    co2_ppm: int
    damper_pct: float
    firmware_version: str = "1.4.2"


def validate_reading(reading: Reading) -> list[str]:
    """Return a list of validation problems; empty means the reading is good."""
    problems = []
    if not TEMP_RANGE_C[0] <= reading.temp_c <= TEMP_RANGE_C[1]:
        problems.append(f"temp_c {reading.temp_c} outside {TEMP_RANGE_C}")
    if not HUMIDITY_RANGE_PCT[0] <= reading.humidity_pct <= HUMIDITY_RANGE_PCT[1]:
        problems.append(f"humidity_pct {reading.humidity_pct} outside {HUMIDITY_RANGE_PCT}")
    if not CO2_RANGE_PPM[0] <= reading.co2_ppm <= CO2_RANGE_PPM[1]:
        problems.append(f"co2_ppm {reading.co2_ppm} outside {CO2_RANGE_PPM}")
    if not DAMPER_RANGE_PCT[0] <= reading.damper_pct <= DAMPER_RANGE_PCT[1]:
        problems.append(f"damper_pct {reading.damper_pct} outside {DAMPER_RANGE_PCT}")
    if not reading.zone_id:
        problems.append("zone_id is empty")
    return problems


class TelemetryStore:
    """SQLite-backed store for controller readings."""

    def __init__(self, db_path: str = ":memory:"):
        self.conn = sqlite3.connect(db_path)
        self.conn.executescript(SCHEMA)
        self.latest: dict[str, Reading] = {}

    def ingest(self, reading: Reading) -> tuple[bool, list[str]]:
        """Validate and store one reading. Returns (stored, problems)."""
        problems = validate_reading(reading)
        if problems:
            return False, problems
        self.conn.execute(
            "INSERT INTO readings (zone_id, ts, temp_c, humidity_pct, co2_ppm,"
            " damper_pct, firmware_version) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                reading.zone_id,
                reading.ts,
                reading.temp_c,
                reading.humidity_pct,
                reading.co2_ppm,
                reading.damper_pct,
                reading.firmware_version,
            ),
        )
        self.conn.commit()
        self.latest[reading.zone_id] = reading
        return True, []

    def ingest_batch(self, readings: list[Reading]) -> dict:
        """Ingest a batch; bad readings are counted, not fatal."""
        stored, rejected = 0, 0
        reasons: list[str] = []
        for reading in readings:
            ok, problems = self.ingest(reading)
            if ok:
                stored += 1
            else:
                rejected += 1
                reasons.extend(problems)
        return {"stored": stored, "rejected": rejected, "reasons": reasons}

    def readings_for_zone(self, zone_id: str, limit: int = 100) -> list[dict]:
        """Most recent readings for a zone, newest first."""
        rows = self.conn.execute(
            "SELECT zone_id, ts, temp_c, humidity_pct, co2_ppm, damper_pct,"
            " firmware_version FROM readings WHERE zone_id = ?"
            " ORDER BY ts DESC LIMIT ?",
            (zone_id, limit),
        ).fetchall()
        keys = ("zone_id", "ts", "temp_c", "humidity_pct", "co2_ppm",
                "damper_pct", "firmware_version")
        return [dict(zip(keys, row)) for row in rows]

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM readings").fetchone()[0]

    def close(self) -> None:
        self.conn.close()
