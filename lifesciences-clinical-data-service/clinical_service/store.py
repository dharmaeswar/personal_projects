"""Seeded SQLite store for the Life Sciences Clinical Data Service.

All data is synthetic and generated with a fixed seed, so every run
produces the same rows. Nothing here is real patient or trial data.
"""

import random
import sqlite3

STUDIES = [
    ("ST-101", "Oncology", "Phase II"),
    ("ST-102", "Cardiology", "Phase III"),
    ("ST-103", "Neurology", "Phase II"),
]

LAB_CODES = ["HGB", "ALT", "CREAT"]
# Plausible synthetic ranges per lab code (low, high).
LAB_RANGES = {"HGB": (11.0, 17.0), "ALT": (7.0, 56.0), "CREAT": (0.5, 1.4)}

# Planted bad rows, each caught by exactly one validation rule.
# (kind, payload) — kind names the rule that must catch it.
PLANTED_BAD_ROWS = [
    ("negative_value", {"visit_id": "V-0001", "lab_code": "HGB", "value": -4.2}),
    ("missing_subject", {"visit_id": "V-9999", "lab_code": "ALT", "value": 22.0}),
    ("duplicate_visit", {"visit_id": "V-0002", "lab_code": "CREAT", "value": 0.9}),
    ("unknown_lab_code", {"visit_id": "V-0003", "lab_code": "XYZ", "value": 10.0}),
    ("out_of_range_date", {"visit_id": "V-0004", "lab_code": "HGB", "value": 13.1,
                          "visit_date": "2020-01-01"}),
    ("missing_value", {"visit_id": "V-0005", "lab_code": "ALT", "value": None}),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS studies (
    study_id TEXT PRIMARY KEY, therapy_area TEXT NOT NULL, phase TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS subjects (
    subject_id TEXT PRIMARY KEY, study_id TEXT NOT NULL REFERENCES studies(study_id),
    age INTEGER NOT NULL, sex TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS visits (
    visit_id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES subjects(subject_id),
    visit_date TEXT NOT NULL, visit_number INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS lab_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT, visit_id TEXT NOT NULL REFERENCES visits(visit_id),
    lab_code TEXT NOT NULL, value REAL NOT NULL);
CREATE TABLE IF NOT EXISTS quarantine (
    quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,
    rule TEXT NOT NULL, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_subjects_study ON subjects(study_id);
CREATE INDEX IF NOT EXISTS idx_visits_subject ON visits(subject_id);
CREATE INDEX IF NOT EXISTS idx_labs_visit ON lab_results(visit_id);
CREATE INDEX IF NOT EXISTS idx_labs_code ON lab_results(lab_code);
"""


def connect(db_path=":memory:"):
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def seed(conn):
    """Insert the deterministic synthetic dataset. Returns row counts."""
    rng = random.Random(11)
    conn.executemany("INSERT INTO studies VALUES (?, ?, ?)", STUDIES)
    subjects = []
    for study_id, _, _ in STUDIES:
        for i in range(16):
            subjects.append(
                (f"{study_id}-S{i + 1:02d}", study_id,
                 rng.randint(24, 78), rng.choice(["F", "M"]))
            )
    conn.executemany("INSERT INTO subjects VALUES (?, ?, ?, ?)", subjects)
    visits = []
    for subject_id, _, _, _ in subjects:
        for n in range(1, 6):
            visits.append(
                (f"V-{len(visits) + 1:04d}", subject_id,
                 f"2026-{rng.randint(1, 10):02d}-{rng.randint(1, 28):02d}", n)
            )
    conn.executemany("INSERT INTO visits VALUES (?, ?, ?, ?)", visits)
    labs = []
    for visit_id, _, _, _ in visits:
        for code in LAB_CODES:
            lo, hi = LAB_RANGES[code]
            labs.append((visit_id, code, round(rng.uniform(lo, hi), 2)))
    conn.executemany(
        "INSERT INTO lab_results (visit_id, lab_code, value) VALUES (?, ?, ?)", labs
    )
    conn.commit()
    return {"studies": 3, "subjects": len(subjects),
            "visits": len(visits), "lab_results": len(labs)}


def subjects_by_study(conn, study_id):
    return [dict(r) for r in conn.execute(
        "SELECT subject_id, age, sex FROM subjects WHERE study_id = ? ORDER BY subject_id",
        (study_id,))]


def visits_for_subject(conn, subject_id):
    return [dict(r) for r in conn.execute(
        "SELECT visit_id, visit_date, visit_number FROM visits "
        "WHERE subject_id = ? ORDER BY visit_number", (subject_id,))]


def labs_for_visit(conn, visit_id):
    return [dict(r) for r in conn.execute(
        "SELECT lab_code, value FROM lab_results WHERE visit_id = ? ORDER BY lab_code",
        (visit_id,))]


def lab_means_sql(conn, study_id):
    """Mean lab value per code, computed in SQL."""
    rows = conn.execute(
        "SELECT l.lab_code, AVG(l.value) AS mean_value, COUNT(*) AS n "
        "FROM lab_results l JOIN visits v ON v.visit_id = l.visit_id "
        "JOIN subjects s ON s.subject_id = v.subject_id "
        "WHERE s.study_id = ? GROUP BY l.lab_code ORDER BY l.lab_code",
        (study_id,))
    return {r["lab_code"]: (r["mean_value"], r["n"]) for r in rows}


def lab_means_python(conn, study_id):
    """Same means, computed in Python from the raw rows (reconciliation)."""
    rows = conn.execute(
        "SELECT l.lab_code, l.value FROM lab_results l "
        "JOIN visits v ON v.visit_id = l.visit_id "
        "JOIN subjects s ON s.subject_id = v.subject_id WHERE s.study_id = ?",
        (study_id,))
    totals, counts = {}, {}
    for r in rows:
        totals[r["lab_code"]] = totals.get(r["lab_code"], 0.0) + r["value"]
        counts[r["lab_code"]] = counts.get(r["lab_code"], 0) + 1
    return {code: (totals[code] / counts[code], counts[code]) for code in totals}


def explain_uses_index(conn, query, params=()):
    """True when SQLite's query plan for `query` uses an index."""
    plan = conn.execute("EXPLAIN QUERY PLAN " + query, params).fetchall()
    return any("USING INDEX" in row[3] for row in plan)
