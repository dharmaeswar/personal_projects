"""SQLite storage for SPC measurements.

Two tables: lots (one row per production lot) and measurements (one row
per reading, linked to its lot, with a subgroup number inside the lot).
"""

import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS lots (
    lot_id TEXT PRIMARY KEY,
    characteristic TEXT NOT NULL,
    unit TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_id TEXT NOT NULL REFERENCES lots(lot_id),
    subgroup INTEGER NOT NULL,
    value REAL NOT NULL
);
"""


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def add_lot(conn, lot_id, characteristic, unit):
    conn.execute(
        "INSERT OR REPLACE INTO lots VALUES (?, ?, ?)",
        (lot_id, characteristic, unit),
    )
    conn.commit()


def add_measurements(conn, lot_id, subgroup, values):
    conn.executemany(
        "INSERT INTO measurements (lot_id, subgroup, value) VALUES (?, ?, ?)",
        [(lot_id, subgroup, v) for v in values],
    )
    conn.commit()


def subgroups_for_lot(conn, lot_id):
    """Return subgroups (lists of values, in subgroup order) for a lot."""
    rows = conn.execute(
        "SELECT subgroup, value FROM measurements "
        "WHERE lot_id = ? ORDER BY subgroup, id",
        (lot_id,),
    ).fetchall()
    groups = {}
    for subgroup, value in rows:
        groups.setdefault(subgroup, []).append(value)
    return [groups[k] for k in sorted(groups)]


def all_values_for_lot(conn, lot_id):
    rows = conn.execute(
        "SELECT value FROM measurements WHERE lot_id = ? ORDER BY id",
        (lot_id,),
    ).fetchall()
    return [row[0] for row in rows]
