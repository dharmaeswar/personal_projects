"""Normalize raw telemetry into one schema and store it in SQLite.

Normalized schema: event_id, ts, source, actor, asset, action, outcome,
ip, country, asn, details_json. Rows missing a required field, or with a
non-integer ts, are quarantined with a reason instead of being dropped
silently. Duplicate event_ids keep the first row; later copies are
quarantined as duplicates.
"""
from __future__ import annotations

import json
import sqlite3

REQUIRED = ("event_id", "ts", "source", "actor", "action", "outcome")
SOURCES = ("identity", "cloud", "endpoint", "build")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    ts INTEGER NOT NULL,
    source TEXT NOT NULL,
    actor TEXT NOT NULL,
    asset TEXT,
    action TEXT NOT NULL,
    outcome TEXT NOT NULL,
    ip TEXT,
    country TEXT,
    asn TEXT,
    details_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quarantine (
    event_id TEXT,
    reason TEXT NOT NULL,
    raw_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
    finding_id TEXT PRIMARY KEY,
    rule_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    actor TEXT,
    asset TEXT,
    ts INTEGER NOT NULL,
    summary TEXT NOT NULL,
    evidence_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS actions (
    action_id TEXT PRIMARY KEY,
    finding_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def normalize(raw: dict) -> tuple[dict | None, str | None]:
    """Return (normalized, None) or (None, quarantine_reason)."""
    for field in REQUIRED:
        if field not in raw or raw[field] in (None, ""):
            return None, f"missing required field: {field}"
    if raw["source"] not in SOURCES:
        return None, f"unknown source: {raw['source']}"
    if not isinstance(raw["ts"], int) or isinstance(raw["ts"], bool):
        return None, "ts is not an integer"
    details = raw.get("details")
    if details is None:
        details = {}
    if not isinstance(details, dict):
        return None, "details is not an object"
    return {
        "event_id": str(raw["event_id"]),
        "ts": raw["ts"],
        "source": raw["source"],
        "actor": str(raw["actor"]),
        "asset": str(raw.get("asset") or ""),
        "action": str(raw["action"]),
        "outcome": str(raw["outcome"]),
        "ip": str(raw.get("ip") or ""),
        "country": str(raw.get("country") or ""),
        "asn": str(raw.get("asn") or ""),
        "details_json": json.dumps(details, sort_keys=True),
    }, None


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def load_events(conn: sqlite3.Connection, raw_events: list[dict]) -> dict:
    """Normalize and store events. Returns counts by outcome."""
    counts = {"stored": 0, "quarantined": 0, "duplicates": 0}
    seen: set[str] = set()
    for raw in raw_events:
        norm, reason = normalize(raw)
        if norm is None:
            conn.execute(
                "INSERT INTO quarantine (event_id, reason, raw_json) VALUES (?, ?, ?)",
                (str(raw.get("event_id") or ""), reason, json.dumps(raw, default=str)),
            )
            counts["quarantined"] += 1
            continue
        if norm["event_id"] in seen:
            conn.execute(
                "INSERT INTO quarantine (event_id, reason, raw_json) VALUES (?, ?, ?)",
                (norm["event_id"], "duplicate event_id",
                 json.dumps(raw, default=str)),
            )
            counts["duplicates"] += 1
            continue
        seen.add(norm["event_id"])
        conn.execute(
            "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (norm["event_id"], norm["ts"], norm["source"], norm["actor"],
             norm["asset"], norm["action"], norm["outcome"], norm["ip"],
             norm["country"], norm["asn"], norm["details_json"]),
        )
        counts["stored"] += 1
    conn.commit()
    return counts


def fetch_events(conn: sqlite3.Connection) -> list[dict]:
    """All stored events as dicts, ordered by ts."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM events ORDER BY ts").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["details"] = json.loads(d.pop("details_json"))
        out.append(d)
    return out
