"""SQLite store for the VIZIO Content Services API.

A small relational store behind the content catalog and playback sessions.
SQLite stands in for the MySQL/PostgreSQL relational database the team runs
in production; every query here is plain SQL with parameters, so the same
statements map directly onto either engine.
"""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS titles (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    genre TEXT NOT NULL,
    release_year INTEGER NOT NULL,
    rating TEXT NOT NULL,
    duration_min INTEGER NOT NULL,
    popularity INTEGER NOT NULL,
    available_from TEXT NOT NULL,
    available_to TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title_id TEXT NOT NULL REFERENCES titles(id),
    device_id TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    status TEXT NOT NULL,
    position_sec INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    ended_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_titles_genre ON titles(genre);
CREATE INDEX IF NOT EXISTS idx_sessions_title ON sessions(title_id);
"""


def connect(path=":memory:"):
    """Open a SQLite connection with the schema applied."""
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def insert_title(conn, title):
    conn.execute(
        "INSERT INTO titles (id, title, genre, release_year, rating,"
        " duration_min, popularity, available_from, available_to)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            title["id"],
            title["title"],
            title["genre"],
            title["release_year"],
            title["rating"],
            title["duration_min"],
            title["popularity"],
            title["available_from"],
            title["available_to"],
        ),
    )
    conn.commit()


def get_title(conn, title_id):
    row = conn.execute(
        "SELECT * FROM titles WHERE id = ?", (title_id,)
    ).fetchone()
    return dict(row) if row else None


def list_titles(conn, genre=None, query=None, min_year=None, limit=20):
    """Catalog search: genre filter, title substring, year floor, capped."""
    sql = "SELECT * FROM titles WHERE 1 = 1"
    params = []
    if genre:
        sql += " AND genre = ?"
        params.append(genre)
    if query:
        sql += " AND lower(title) LIKE ?"
        params.append("%" + query.lower() + "%")
    if min_year:
        sql += " AND release_year >= ?"
        params.append(min_year)
    sql += " ORDER BY popularity DESC, title ASC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def insert_session(conn, session):
    conn.execute(
        "INSERT INTO sessions (id, title_id, device_id, idempotency_key,"
        " status, position_sec, started_at, ended_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            session["id"],
            session["title_id"],
            session["device_id"],
            session.get("idempotency_key"),
            session["status"],
            session["position_sec"],
            session["started_at"],
            session.get("ended_at"),
        ),
    )
    conn.commit()


def get_session(conn, session_id):
    row = conn.execute(
        "SELECT * FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()
    return dict(row) if row else None


def get_session_by_key(conn, idempotency_key):
    row = conn.execute(
        "SELECT * FROM sessions WHERE idempotency_key = ?",
        (idempotency_key,),
    ).fetchone()
    return dict(row) if row else None


def update_session(conn, session_id, position_sec=None, status=None,
                   ended_at=None):
    """Update progress / status; only the supplied columns change."""
    sets, params = [], []
    if position_sec is not None:
        sets.append("position_sec = ?")
        params.append(position_sec)
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if ended_at is not None:
        sets.append("ended_at = ?")
        params.append(ended_at)
    if not sets:
        return
    params.append(session_id)
    conn.execute(
        "UPDATE sessions SET " + ", ".join(sets) + " WHERE id = ?", params
    )
    conn.commit()


def count_sessions(conn, title_id=None):
    if title_id:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM sessions WHERE title_id = ?",
            (title_id,),
        ).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()
    return row["n"]
