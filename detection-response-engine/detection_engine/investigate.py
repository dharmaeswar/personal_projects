"""SQL investigation helpers — the queries a responder runs in a SIEM
against the normalized events and findings tables.
"""
from __future__ import annotations

import sqlite3


def events_by_actor(conn: sqlite3.Connection, actor: str, limit: int = 50) -> list[dict]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT event_id, ts, source, actor, action, outcome, ip, country, asn "
        "FROM events WHERE actor = ? ORDER BY ts DESC LIMIT ?",
        (actor, limit)).fetchall()
    return [dict(r) for r in rows]


def failed_logins_by_ip(conn: sqlite3.Connection) -> list[dict]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT ip, COUNT(*) AS failures, MIN(ts) AS first_seen, MAX(ts) AS last_seen "
        "FROM events WHERE source = 'identity' AND action = 'login' "
        "AND outcome = 'failure' GROUP BY ip ORDER BY failures DESC").fetchall()
    return [dict(r) for r in rows]


def events_in_window(conn: sqlite3.Connection, start_ts: int, end_ts: int,
                     actor: str | None = None) -> list[dict]:
    conn.row_factory = sqlite3.Row
    if actor:
        rows = conn.execute(
            "SELECT * FROM events WHERE ts BETWEEN ? AND ? AND actor = ? ORDER BY ts",
            (start_ts, end_ts, actor)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM events WHERE ts BETWEEN ? AND ? ORDER BY ts",
            (start_ts, end_ts)).fetchall()
    return [dict(r) for r in rows]


def findings_by_rule(conn: sqlite3.Connection) -> list[dict]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT rule_id, severity, COUNT(*) AS n FROM findings "
        "GROUP BY rule_id, severity ORDER BY rule_id").fetchall()
    return [dict(r) for r in rows]


def timeline_for_finding(conn: sqlite3.Connection, finding: dict,
                         before_s: int = 3600, after_s: int = 3600) -> list[dict]:
    """Events around a finding for the same actor — the responder's timeline."""
    return events_in_window(conn, finding["ts"] - before_s,
                            finding["ts"] + after_s, finding["actor"])
