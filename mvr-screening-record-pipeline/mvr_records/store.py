"""Relational store for screening orders, records, and quarantine.

SQLite with a plain portable schema (orders / records / quarantine /
incidents) — the same shape a PostgreSQL + ORM deployment would use.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict

from .normalize import CanonicalRecord
from .validate import QuarantineEntry


SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    license_number TEXT NOT NULL,
    driver_name TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS records (
    fingerprint TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quarantine (
    fingerprint TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    license_number TEXT NOT NULL,
    provider TEXT NOT NULL,
    reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    root_cause TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str = ":memory:"):
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def create_order(self, order_id: str, license_number: str, driver_name: str) -> None:
        self.conn.execute(
            "INSERT INTO orders VALUES (?, ?, ?, 'OPEN')",
            (order_id, license_number, driver_name),
        )
        self.conn.commit()

    def set_order_status(self, order_id: str, status: str) -> None:
        self.conn.execute(
            "UPDATE orders SET status = ? WHERE order_id = ?",
            (status, order_id),
        )
        self.conn.commit()

    def save_record(self, order_id: str, rec: CanonicalRecord) -> bool:
        """Save a deduped record; False when the fingerprint already exists."""
        try:
            self.conn.execute(
                "INSERT INTO records VALUES (?, ?, ?)",
                (rec.fingerprint, order_id, json.dumps(rec.to_dict())),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def save_quarantine(self, order_id: str, entry: QuarantineEntry) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO quarantine VALUES (?, ?, ?, ?, ?)",
            (entry.fingerprint, order_id, entry.license_number,
             entry.provider, entry.reason),
        )
        self.conn.commit()

    def log_incident(self, order_id: str, summary: str, root_cause: str) -> None:
        self.conn.execute(
            "INSERT INTO incidents (order_id, summary, root_cause) VALUES (?, ?, ?)",
            (order_id, summary, root_cause),
        )
        self.conn.commit()

    def records_for(self, order_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT payload FROM records WHERE order_id = ? ORDER BY fingerprint",
            (order_id,),
        ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def quarantine_for(self, order_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT fingerprint, license_number, provider, reason FROM quarantine"
            " WHERE order_id = ? ORDER BY fingerprint",
            (order_id,),
        ).fetchall()
        return [
            {"fingerprint": r[0], "license_number": r[1],
             "provider": r[2], "reason": r[3]}
            for r in rows
        ]

    def incidents_for(self, order_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT summary, root_cause FROM incidents WHERE order_id = ?",
            (order_id,),
        ).fetchall()
        return [{"summary": r[0], "root_cause": r[1]} for r in rows]
