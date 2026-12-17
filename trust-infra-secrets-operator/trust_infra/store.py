# Persistence for the secrets operator.
#
# SQLite is the LOCAL STAND-IN for MySQL: the schema is written in portable
# SQL with the same tables, columns and keys a MySQL deployment would use
# (secrets, certificates, claims, audit), so the queries move across with
# only the driver changing. No real MySQL server is involved here.
import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS secrets (
    name TEXT PRIMARY KEY,
    envelope TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    rotated_at REAL
);
CREATE TABLE IF NOT EXISTS certificates (
    name TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    serial TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    not_before REAL NOT NULL,
    not_after REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS claims (
    name TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    spec TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    resource TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);
"""


class Store:
    """A small SQLite-backed store. One instance owns one database file."""

    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # -- secrets ---------------------------------------------------------
    def put_secret(self, name, envelope, now=None):
        now = time.time() if now is None else now
        row = self.conn.execute(
            "SELECT version FROM secrets WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            self.conn.execute(
                "INSERT INTO secrets (name, envelope, version, created_at,"
                " updated_at, rotated_at) VALUES (?, ?, 1, ?, ?, NULL)",
                (name, json.dumps(envelope), now, now),
            )
            version = 1
        else:
            version = row["version"] + 1
            self.conn.execute(
                "UPDATE secrets SET envelope = ?, version = ?,"
                " updated_at = ?, rotated_at = ? WHERE name = ?",
                (json.dumps(envelope), version, now, now, name),
            )
        self.conn.commit()
        return version

    def get_secret(self, name):
        row = self.conn.execute(
            "SELECT * FROM secrets WHERE name = ?", (name,)
        ).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["envelope"] = json.loads(out["envelope"])
        return out

    def delete_secret(self, name):
        cur = self.conn.execute("DELETE FROM secrets WHERE name = ?", (name,))
        self.conn.commit()
        return cur.rowcount

    def list_secrets(self):
        return [r["name"] for r in self.conn.execute(
            "SELECT name FROM secrets ORDER BY name")]

    # -- certificates ----------------------------------------------------
    def put_certificate(self, cert):
        row = self.conn.execute(
            "SELECT version FROM certificates WHERE name = ?",
            (cert["name"],),
        ).fetchone()
        version = 1 if row is None else row["version"] + 1
        self.conn.execute(
            "INSERT INTO certificates (name, subject, serial, fingerprint,"
            " not_before, not_after, status, version) VALUES (?, ?, ?, ?,"
            " ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET subject=excluded.subject,"
            " serial=excluded.serial, fingerprint=excluded.fingerprint,"
            " not_before=excluded.not_before, not_after=excluded.not_after,"
            " status=excluded.status, version=excluded.version",
            (cert["name"], cert["subject"], cert["serial"], cert["fingerprint"],
             cert["not_before"], cert["not_after"], cert["status"], version),
        )
        self.conn.commit()
        return version

    def get_certificate(self, name):
        row = self.conn.execute(
            "SELECT * FROM certificates WHERE name = ?", (name,)
        ).fetchone()
        return dict(row) if row is not None else None

    def list_certificates(self):
        rows = self.conn.execute(
            "SELECT * FROM certificates ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    # -- claims ----------------------------------------------------------
    def put_claim(self, name, kind, spec, now=None):
        now = time.time() if now is None else now
        self.conn.execute(
            "INSERT INTO claims (name, kind, spec, updated_at) VALUES"
            " (?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET kind=excluded.kind,"
            " spec=excluded.spec, updated_at=excluded.updated_at",
            (name, kind, json.dumps(spec), now),
        )
        self.conn.commit()

    def list_claims(self):
        rows = self.conn.execute("SELECT * FROM claims ORDER BY name").fetchall()
        return [{"name": r["name"], "kind": r["kind"],
                 "spec": json.loads(r["spec"])} for r in rows]

    def delete_claim(self, name):
        cur = self.conn.execute("DELETE FROM claims WHERE name = ?", (name,))
        self.conn.commit()
        return cur.rowcount

    def close(self):
        self.conn.close()
