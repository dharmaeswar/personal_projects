"""PostgreSQL-modeled persistence for the identity service.

The JD names PostgreSQL as the relational store (behind RDS in the
deploy notes). This module carries the production DDL as a plain string
— the schema the service would create on RDS Postgres — and a
``SqliteIdentityStore`` that implements the same tables and queries
against SQLite for local runs and tests. SQLite stands in locally the
way the member-care project lets SQLite stand in for BigQuery: the SQL
is written to the Postgres DDL first, and the SQLite dialect differences
(``JSONB`` -> ``TEXT`` holding JSON, ``TIMESTAMPTZ`` -> ISO text,
``ON CONFLICT`` works in both) are documented, not hidden.

Tables
------
- ``identity_events`` — every accepted raw event, one row per event,
  with identifiers as JSON and the validated timestamp.
- ``identity_clusters`` — one row per resolved identity cluster, with
  the aggregated profile (event counts, channels, identifier types).
- ``identity_links`` — one row per identifier -> cluster membership,
  so a lookup is a single indexed query instead of a graph walk.
- ``audience_exports`` — one row per audience export run, with the
  segment, destination, row counts and the reconciliation manifest.

Nothing here claims a live Postgres connection: there is no database
server in this repo, and the store's tests run against SQLite.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Dict, List, Optional

POSTGRES_DDL = """
-- PostgreSQL DDL for the identity service (deploy target: RDS Postgres).
-- Run with: psql "$DATABASE_URL" -f schema.sql
CREATE TABLE IF NOT EXISTS identity_events (
    event_id        BIGSERIAL PRIMARY KEY,
    ts              TIMESTAMPTZ NOT NULL,
    identifiers     JSONB NOT NULL,
    channel         TEXT NOT NULL,
    event_type      TEXT NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON identity_events (ts);

CREATE TABLE IF NOT EXISTS identity_clusters (
    cluster_id      TEXT PRIMARY KEY,
    identifiers     JSONB NOT NULL,
    identifier_types JSONB NOT NULL,
    event_count     INTEGER NOT NULL DEFAULT 0,
    event_types     JSONB NOT NULL DEFAULT '{}'::jsonb,
    channels        JSONB NOT NULL DEFAULT '[]'::jsonb,
    first_seen      TIMESTAMPTZ,
    last_seen       TIMESTAMPTZ,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS identity_links (
    identifier      TEXT NOT NULL,
    cluster_id      TEXT NOT NULL REFERENCES identity_clusters (cluster_id),
    PRIMARY KEY (identifier, cluster_id)
);
CREATE INDEX IF NOT EXISTS idx_links_cluster ON identity_links (cluster_id);

CREATE TABLE IF NOT EXISTS audience_exports (
    export_id       BIGSERIAL PRIMARY KEY,
    segment         TEXT NOT NULL,
    destination     TEXT NOT NULL,
    valid_rows      INTEGER NOT NULL DEFAULT 0,
    quarantined_rows INTEGER NOT NULL DEFAULT 0,
    manifest        JSONB NOT NULL DEFAULT '{}'::jsonb,
    exported_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

_SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS identity_events (
    event_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    identifiers TEXT NOT NULL,
    channel     TEXT NOT NULL,
    event_type  TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON identity_events (ts);
CREATE TABLE IF NOT EXISTS identity_clusters (
    cluster_id       TEXT PRIMARY KEY,
    identifiers      TEXT NOT NULL,
    identifier_types TEXT NOT NULL,
    event_count      INTEGER NOT NULL DEFAULT 0,
    event_types      TEXT NOT NULL DEFAULT '{}',
    channels         TEXT NOT NULL DEFAULT '[]',
    first_seen       TEXT,
    last_seen        TEXT,
    updated_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS identity_links (
    identifier TEXT NOT NULL,
    cluster_id TEXT NOT NULL,
    PRIMARY KEY (identifier, cluster_id)
);
CREATE INDEX IF NOT EXISTS idx_links_cluster ON identity_links (cluster_id);
CREATE TABLE IF NOT EXISTS audience_exports (
    export_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    segment          TEXT NOT NULL,
    destination      TEXT NOT NULL,
    valid_rows       INTEGER NOT NULL DEFAULT 0,
    quarantined_rows INTEGER NOT NULL DEFAULT 0,
    manifest         TEXT NOT NULL DEFAULT '{}',
    exported_at      TEXT NOT NULL
);
"""


class SqliteIdentityStore:
    """SQLite stand-in for the Postgres schema above.

    Same tables, same queries, same upsert semantics; only the column
    types differ (JSON text instead of JSONB, ISO text instead of
    TIMESTAMPTZ). A row written here round-trips through the same
    ``save_events`` / ``save_clusters`` / ``lookup`` / ``list_clusters``
    calls the Postgres implementation would expose.
    """

    def __init__(self, path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SQLITE_SCHEMA)

    def save_events(self, events: List[dict]) -> int:
        """Insert accepted events; returns the row count written."""
        rows = [
            (
                event["ts"],
                json.dumps(event["identifiers"], sort_keys=True),
                event["channel"],
                event["event_type"],
                event.get("ingested_at", event["ts"]),
            )
            for event in events
        ]
        self._conn.executemany(
            "INSERT INTO identity_events"
            " (ts, identifiers, channel, event_type, ingested_at)"
            " VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        self._conn.commit()
        return len(rows)

    def save_clusters(self, profiles: Dict[str, object]) -> int:
        """Upsert one cluster row per profile plus its identifier links."""
        for profile in profiles.values():
            data = profile.to_dict()
            self._conn.execute(
                "INSERT INTO identity_clusters"
                " (cluster_id, identifiers, identifier_types, event_count,"
                "  event_types, channels, first_seen, last_seen, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(cluster_id) DO UPDATE SET"
                " identifiers=excluded.identifiers,"
                " identifier_types=excluded.identifier_types,"
                " event_count=excluded.event_count,"
                " event_types=excluded.event_types,"
                " channels=excluded.channels,"
                " first_seen=excluded.first_seen,"
                " last_seen=excluded.last_seen,"
                " updated_at=excluded.updated_at",
                (
                    data["cluster_id"],
                    json.dumps(data["identifiers"]),
                    json.dumps(data["identifier_types"]),
                    data["event_count"],
                    json.dumps(data["event_types"]),
                    json.dumps(data["channels"]),
                    data["first_seen"],
                    data["last_seen"],
                    data["last_seen"],
                ),
            )
            self._conn.execute(
                "DELETE FROM identity_links WHERE cluster_id = ?",
                (data["cluster_id"],),
            )
            self._conn.executemany(
                "INSERT OR IGNORE INTO identity_links (identifier, cluster_id)"
                " VALUES (?, ?)",
                [(ident, data["cluster_id"]) for ident in data["identifiers"]],
            )
        self._conn.commit()
        return len(profiles)

    def lookup(self, identifier: str) -> Optional[str]:
        """Cluster ID for one identifier, or None if unknown."""
        row = self._conn.execute(
            "SELECT cluster_id FROM identity_links WHERE identifier = ?",
            (identifier,),
        ).fetchone()
        return row["cluster_id"] if row else None

    def list_clusters(self) -> List[dict]:
        """Every cluster, most events first, with its stored profile."""
        rows = self._conn.execute(
            "SELECT * FROM identity_clusters"
            " ORDER BY event_count DESC, cluster_id ASC"
        ).fetchall()
        return [
            {
                "cluster_id": row["cluster_id"],
                "identifiers": json.loads(row["identifiers"]),
                "identifier_types": json.loads(row["identifier_types"]),
                "event_count": row["event_count"],
                "event_types": json.loads(row["event_types"]),
                "channels": json.loads(row["channels"]),
                "first_seen": row["first_seen"],
                "last_seen": row["last_seen"],
            }
            for row in rows
        ]

    def record_export(
        self, segment: str, destination: str, manifest: dict
    ) -> int:
        """Persist one audience-export run; returns its export ID."""
        cursor = self._conn.execute(
            "INSERT INTO audience_exports"
            " (segment, destination, valid_rows, quarantined_rows,"
            "  manifest, exported_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                segment,
                destination,
                manifest.get("valid_rows", 0),
                manifest.get("quarantined_rows", 0),
                json.dumps(manifest, sort_keys=True),
                manifest.get("exported_at", ""),
            ),
        )
        self._conn.commit()
        return cursor.lastrowid

    def count_events(self) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM identity_events"
        ).fetchone()
        return row["n"]

    def close(self) -> None:
        self._conn.close()
