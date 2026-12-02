"""Audit log: every access decision lands in SQLite, queryable by
actor, decision, and date.
"""

from __future__ import annotations

import sqlite3


def init_db(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS audit_log (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               ts TEXT NOT NULL,
               actor TEXT NOT NULL,
               action TEXT NOT NULL,
               resource TEXT NOT NULL,
               decision TEXT NOT NULL,
               reason TEXT NOT NULL
           )"""
    )
    conn.commit()
    return conn


def log_event(conn: sqlite3.Connection, ts: str, actor: str, action: str,
              resource: str, decision: str, reason: str) -> int:
    cur = conn.execute(
        "INSERT INTO audit_log (ts, actor, action, resource, decision, reason)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (ts, actor, action, resource, decision, reason),
    )
    conn.commit()
    return cur.lastrowid


def events_by_actor(conn: sqlite3.Connection, actor: str) -> list[dict]:
    rows = conn.execute(
        "SELECT ts, actor, action, resource, decision, reason FROM audit_log"
        " WHERE actor = ? ORDER BY id",
        (actor,),
    ).fetchall()
    return [dict(zip(("ts", "actor", "action", "resource", "decision", "reason"), r))
            for r in rows]


def decision_counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute(
        "SELECT decision, COUNT(*) FROM audit_log GROUP BY decision"
    ).fetchall()
    return {decision: count for decision, count in rows}
