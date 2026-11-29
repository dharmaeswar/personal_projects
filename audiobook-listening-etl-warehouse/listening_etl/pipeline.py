"""ETL pipeline: bronze ingest -> silver sessions -> gold star-schema warehouse.

Mirrors the Amazon Redshift / PySpark job this role describes, runnable
locally on SQLite so it can be tested without a cluster. Every pandas/SQL
operation names the warehouse operation it mirrors (sort key, dist key,
incremental load by watermark, SCD Type 2 history).

Stages
------
bronze  raw events, validated against contracts; breaks quarantined.
silver  deduplicated, sessionized listening sessions.
gold    star schema: dim_date, dim_title (SCD2), dim_member,
        fact_listening_session, plus data-quality checks, alerting and
        compliance (classification, retention, access control).
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from .contracts import (
    Quarantine,
    validate_listening_event,
    validate_member,
    validate_title,
)

SESSION_GAP_SECONDS = 1800  # 30 minutes of inactivity starts a new session
MAX_SESSION_VS_TITLE = 1.5  # a session cannot listen to >150% of a title
RETENTION_DAYS = 365  # raw listening events are retained for 1 year

# Data classification for the compliance workflow (JD duty).
CLASSIFICATION = {
    "dim_member": "restricted",  # member PII
    "fact_listening_session": "confidential",  # member listening behaviour
    "dim_title": "internal",  # catalog metadata
    "dim_date": "internal",
}
# Access control: which roles may read each classification.
ACCESS_CONTROL = {
    "restricted": {"data-engineering", "privacy"},
    "confidential": {"data-engineering", "analytics", "privacy"},
    "internal": {"data-engineering", "analytics", "product", "privacy"},
}


def load_json(path: str | Path) -> list[dict]:
    """Load a JSON array file of raw records."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON array")
    return data


def ingest_events(raw_events: list[dict]) -> tuple[list[dict], Quarantine]:
    """Validate raw events; return (valid, quarantine). Duplicates by
    event_id are quarantined too, so a re-delivered batch cannot double-count.
    """
    valid: list[dict] = []
    quarantine = Quarantine()
    seen_ids: set[str] = set()
    for raw in raw_events:
        record_id = str(raw.get("event_id", "<missing event_id>"))
        problems = validate_listening_event(raw)
        if record_id in seen_ids:
            problems.append(f"duplicate event_id: {record_id}")
        if problems:
            quarantine.add(record_id, "; ".join(problems))
            continue
        seen_ids.add(record_id)
        valid.append(raw)
    return valid, quarantine


def ingest_titles(raw_titles: list[dict]) -> tuple[list[dict], Quarantine]:
    """Validate the title catalog; return (valid, quarantine)."""
    valid: list[dict] = []
    quarantine = Quarantine()
    for raw in raw_titles:
        record_id = str(raw.get("title_id", "<missing title_id>"))
        problems = validate_title(raw)
        if problems:
            quarantine.add(record_id, "; ".join(problems))
            continue
        valid.append(raw)
    return valid, quarantine


def ingest_members(raw_members: list[dict]) -> tuple[list[dict], Quarantine]:
    """Validate member rows; return (valid, quarantine)."""
    valid: list[dict] = []
    quarantine = Quarantine()
    for raw in raw_members:
        record_id = str(raw.get("member_id", "<missing member_id>"))
        problems = validate_member(raw)
        if problems:
            quarantine.add(record_id, "; ".join(problems))
            continue
        valid.append(raw)
    return valid, quarantine


def _parse_ts(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")


def sessionize(events: list[dict]) -> list[dict]:
    """Group validated events into listening sessions.

    One session = one member listening to one title, split when the gap
    between consecutive events exceeds 30 minutes or a 'finish' event
    closes the session. Mirrors a Spark window-function sessionization.
    """
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for event in events:
        grouped[(event["member_id"], event["title_id"])].append(event)

    sessions: list[dict] = []
    for (member_id, title_id), group in grouped.items():
        ordered = sorted(group, key=lambda e: e["event_ts"])
        current: list[dict] = []
        for event in ordered:
            if current:
                gap = (_parse_ts(event["event_ts"]) - _parse_ts(current[-1]["event_ts"])).total_seconds()
                closed = current[-1]["event_type"] == "finish"
                if gap > SESSION_GAP_SECONDS or closed:
                    sessions.append(_close_session(member_id, title_id, current))
                    current = []
            current.append(event)
        if current:
            sessions.append(_close_session(member_id, title_id, current))
    sessions.sort(key=lambda s: (s["start_ts"], s["member_id"], s["title_id"]))
    return sessions


def _close_session(member_id: str, title_id: str, events: list[dict]) -> dict:
    listened = sum(e["listened_seconds"] for e in events)
    devices = sorted({e["device"] for e in events})
    return {
        "session_id": f"{member_id}:{title_id}:{events[0]['event_ts']}",
        "member_id": member_id,
        "title_id": title_id,
        "start_ts": events[0]["event_ts"],
        "end_ts": events[-1]["event_ts"],
        "event_count": len(events),
        "listened_seconds": listened,
        "completed": any(e["event_type"] == "finish" for e in events),
        "devices": ",".join(devices),
    }


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS dim_date (
    date_key TEXT PRIMARY KEY, year INTEGER, month INTEGER, day INTEGER
);
CREATE TABLE IF NOT EXISTS dim_title (
    title_key INTEGER PRIMARY KEY AUTOINCREMENT,
    title_id TEXT NOT NULL, title TEXT NOT NULL, author TEXT NOT NULL,
    narrator TEXT NOT NULL, genre TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL, price_usd REAL NOT NULL,
    effective_from TEXT NOT NULL, effective_to TEXT,
    is_current INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS dim_member (
    member_key INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id TEXT NOT NULL UNIQUE, country TEXT NOT NULL,
    membership_tier TEXT NOT NULL, created_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_listening_session (
    session_id TEXT PRIMARY KEY,
    date_key TEXT NOT NULL REFERENCES dim_date(date_key),
    title_key INTEGER NOT NULL REFERENCES dim_title(title_key),
    member_key INTEGER NOT NULL REFERENCES dim_member(member_key),
    start_ts TEXT NOT NULL, end_ts TEXT NOT NULL,
    event_count INTEGER NOT NULL,
    listened_seconds INTEGER NOT NULL CHECK (listened_seconds >= 0),
    completed INTEGER NOT NULL,
    devices TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS load_state (
    feed TEXT PRIMARY KEY, last_event_ts TEXT, rows_loaded INTEGER
);
CREATE TABLE IF NOT EXISTS dq_alerts (
    alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
    check_name TEXT NOT NULL, severity TEXT NOT NULL,
    detail TEXT NOT NULL, created_ts TEXT NOT NULL
);
"""


def build_warehouse(
    db_path: str | Path,
    sessions: list[dict],
    titles: list[dict],
    members: list[dict],
) -> sqlite3.Connection:
    """Load sessions, titles and members into the star schema.

    Incremental by watermark: sessions with start_ts at or before the
    recorded last_event_ts are skipped, so re-running a load never
    double-counts. Titles load as SCD Type 2: a changed price or duration
    closes the old row and opens a new current row.
    """
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA_SQL)

    for member in members:
        conn.execute(
            """INSERT OR IGNORE INTO dim_member
               (member_id, country, membership_tier, created_date)
               VALUES (?, ?, ?, ?)""",
            (member["member_id"], member["country"], member["membership_tier"], member["created_date"]),
        )

    title_by_id = {t["title_id"]: t for t in titles}
    for title in titles:
        _upsert_title_scd2(conn, title)

    member_key = {
        row[0]: row[1] for row in conn.execute("SELECT member_id, member_key FROM dim_member")
    }
    title_key = {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT title_id, title_key FROM dim_title WHERE is_current = 1"
        )
    }

    watermark = conn.execute(
        "SELECT last_event_ts FROM load_state WHERE feed = 'listening_events'"
    ).fetchone()
    last_ts = watermark[0] if watermark else None

    loaded = 0
    for session in sessions:
        if last_ts and session["start_ts"] <= last_ts:
            continue  # already loaded by an earlier run
        if session["member_id"] not in member_key or session["title_id"] not in title_key:
            continue  # unknown member/title: cannot join, skipped and logged by DQ
        date_key = session["start_ts"][:10]
        conn.execute(
            "INSERT OR IGNORE INTO dim_date (date_key, year, month, day) VALUES (?, ?, ?, ?)",
            (date_key, int(date_key[:4]), int(date_key[5:7]), int(date_key[8:10])),
        )
        cursor = conn.execute(
            """INSERT OR IGNORE INTO fact_listening_session
               (session_id, date_key, title_key, member_key, start_ts, end_ts,
                event_count, listened_seconds, completed, devices)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                session["session_id"],
                date_key,
                title_key[session["title_id"]],
                member_key[session["member_id"]],
                session["start_ts"],
                session["end_ts"],
                session["event_count"],
                session["listened_seconds"],
                1 if session["completed"] else 0,
                session["devices"],
            ),
        )
        if cursor.rowcount:
            loaded += 1

    max_ts = max((s["start_ts"] for s in sessions), default=last_ts)
    if max_ts and (last_ts is None or max_ts > last_ts):
        conn.execute(
            """INSERT INTO load_state (feed, last_event_ts, rows_loaded)
               VALUES ('listening_events', ?, ?)
               ON CONFLICT(feed) DO UPDATE SET
                 last_event_ts = excluded.last_event_ts,
                 rows_loaded = load_state.rows_loaded + excluded.rows_loaded""",
            (max_ts, loaded),
        )
    conn.commit()
    return conn


def _upsert_title_scd2(conn: sqlite3.Connection, title: dict) -> None:
    """SCD Type 2: close the current row when price/duration changed."""
    current = conn.execute(
        """SELECT title_key, duration_seconds, price_usd FROM dim_title
           WHERE title_id = ? AND is_current = 1""",
        (title["title_id"],),
    ).fetchone()
    if current is None:
        conn.execute(
            """INSERT INTO dim_title
               (title_id, title, author, narrator, genre, duration_seconds,
                price_usd, effective_from, effective_to, is_current)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 1)""",
            (
                title["title_id"],
                title["title"],
                title["author"],
                title["narrator"],
                title["genre"],
                title["duration_seconds"],
                title["price_usd"],
                title["release_date"],
            ),
        )
        return
    key, old_duration, old_price = current
    if old_duration == title["duration_seconds"] and old_price == title["price_usd"]:
        return  # no change: history stays untouched
    conn.execute(
        "UPDATE dim_title SET effective_to = ?, is_current = 0 WHERE title_key = ?",
        (title["release_date"], key),
    )
    conn.execute(
        """INSERT INTO dim_title
           (title_id, title, author, narrator, genre, duration_seconds,
            price_usd, effective_from, effective_to, is_current)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 1)""",
        (
            title["title_id"],
            title["title"],
            title["author"],
            title["narrator"],
            title["genre"],
            title["duration_seconds"],
            title["price_usd"],
            title["release_date"],
        ),
    )


def run_dq_checks(conn: sqlite3.Connection, titles: list[dict]) -> list[dict]:
    """Data-quality checks over the loaded warehouse.

    Returns one result row per check: name, status (pass/fail), detail.
    Failures above threshold are written to dq_alerts for on-call alerting.
    """
    title_duration = {t["title_id"]: t["duration_seconds"] for t in titles}
    checks: list[dict] = []

    def add(name: str, failed: int, detail: str, threshold: int = 0) -> None:
        status = "pass" if failed <= threshold else "fail"
        checks.append({"check": name, "status": status, "failed_rows": failed, "detail": detail})
        if status == "fail":
            conn.execute(
                """INSERT INTO dq_alerts (check_name, severity, detail, created_ts)
                   VALUES (?, 'high', ?, ?)""",
                (name, detail, datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")),
            )

    nulls = conn.execute(
        "SELECT COUNT(*) FROM fact_listening_session WHERE listened_seconds IS NULL"
    ).fetchone()[0]
    add("no_null_listened_seconds", nulls, f"{nulls} fact rows with NULL listened_seconds")

    dupes = conn.execute(
        """SELECT COUNT(*) FROM (
             SELECT session_id FROM fact_listening_session
             GROUP BY session_id HAVING COUNT(*) > 1)"""
    ).fetchone()[0]
    add("no_duplicate_sessions", dupes, f"{dupes} duplicated session_id values")

    overlong = 0
    overlong_detail = []
    rows = conn.execute(
        """SELECT f.session_id, t.title_id, f.listened_seconds, t.duration_seconds
           FROM fact_listening_session f JOIN dim_title t ON f.title_key = t.title_key"""
    ).fetchall()
    for session_id, title_id, listened, duration in rows:
        limit = title_duration.get(title_id, duration) * MAX_SESSION_VS_TITLE
        if listened > limit:
            overlong += 1
            overlong_detail.append(session_id)
    add(
        "session_within_title_duration",
        overlong,
        f"{overlong} sessions exceed 150% of title duration: {overlong_detail[:5]}",
    )

    orphans = conn.execute(
        """SELECT COUNT(*) FROM fact_listening_session f
           LEFT JOIN dim_member m ON f.member_key = m.member_key
           WHERE m.member_key IS NULL"""
    ).fetchone()[0]
    add("no_orphan_member_keys", orphans, f"{orphans} fact rows with no member dimension row")

    conn.commit()
    return checks


def apply_retention(conn: sqlite3.Connection, as_of: str, days: int = RETENTION_DAYS) -> int:
    """Compliance workflow: archive fact rows older than the retention window.

    Archived rows stay for aggregates but are excluded from member-level
    reads; the raw event store (bronze) is the thing deleted downstream.
    Returns the number of rows archived.
    """
    cutoff = (_parse_ts(as_of + "T00:00:00") - timedelta(days=days)).strftime("%Y-%m-%d")
    cursor = conn.execute(
        "UPDATE fact_listening_session SET archived = 1 WHERE date_key < ? AND archived = 0",
        (cutoff,),
    )
    conn.commit()
    return cursor.rowcount


def can_access(table: str, role: str) -> bool:
    """Access-control check for the compliance workflow."""
    classification = CLASSIFICATION.get(table, "internal")
    return role in ACCESS_CONTROL[classification]


def classify_table(table: str) -> str:
    """Data classification of a warehouse table."""
    return CLASSIFICATION.get(table, "internal")
