"""SQLite-backed store for the member care-operations platform.

The store is the persistence layer. In a cloud deployment the same
repository interface talks to BigQuery for analytics tables and to a
managed relational store for transactional rows; locally SQLite stands
in for both so the service runs with no cloud account. Every SQL
statement here is written in a dialect BigQuery also accepts for the
analytics queries (see care_ops/analytics.py for the BigQuery mapping).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime

PLANS = {"HMO", "PPO", "EPO", "Medicare Advantage", "Medicaid"}
TASK_TYPES = {
    "annual-wellness-visit",
    "medication-review",
    "care-plan-review",
    "referral-follow-up",
    "post-discharge-check",
}
TASK_STATUSES = {"open", "in_progress", "completed", "cancelled"}
APPOINTMENT_TYPES = {"wellness", "follow-up", "specialist", "telehealth"}
APPOINTMENT_STATUSES = {"scheduled", "completed", "cancelled", "no-show"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    age INTEGER NOT NULL CHECK (age >= 0 AND age <= 120),
    plan TEXT NOT NULL,
    risk_score INTEGER NOT NULL CHECK (risk_score >= 0 AND risk_score <= 100),
    conditions_json TEXT NOT NULL DEFAULT '[]',
    enrolled_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS care_tasks (
    id TEXT PRIMARY KEY,
    member_id TEXT NOT NULL REFERENCES members(id),
    task_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    due_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS appointments (
    id TEXT PRIMARY KEY,
    member_id TEXT NOT NULL REFERENCES members(id),
    appointment_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled',
    scheduled_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_member ON care_tasks(member_id);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON care_tasks(status);
CREATE INDEX IF NOT EXISTS idx_appts_member ON appointments(member_id);
"""


class StoreError(ValueError):
    """Raised when a write fails validation or references a missing row."""


def connect(path: str = ":memory:") -> sqlite3.Connection:
    # check_same_thread=False: ThreadingHTTPServer serves each request on
    # its own thread; writes are serialized by CareOpsAPI._lock.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _row_to_member(row: sqlite3.Row) -> dict:
    member = dict(row)
    member["conditions"] = json.loads(member.pop("conditions_json"))
    return member


def create_member(conn: sqlite3.Connection, member: dict) -> dict:
    name = str(member.get("name", "")).strip()
    if not name:
        raise StoreError("name is required")
    age = member.get("age")
    if not isinstance(age, int) or isinstance(age, bool) or not 0 <= age <= 120:
        raise StoreError("age must be an integer between 0 and 120")
    plan = member.get("plan")
    if plan not in PLANS:
        raise StoreError(f"plan must be one of {sorted(PLANS)}")
    risk = member.get("risk_score")
    if not isinstance(risk, int) or isinstance(risk, bool) or not 0 <= risk <= 100:
        raise StoreError("risk_score must be an integer between 0 and 100")
    conditions = member.get("conditions", [])
    if not isinstance(conditions, list) or not all(isinstance(c, str) for c in conditions):
        raise StoreError("conditions must be a list of strings")
    enrolled = member.get("enrolled_on") or date.today().isoformat()
    try:
        date.fromisoformat(enrolled)
    except ValueError:
        raise StoreError("enrolled_on must be an ISO date (YYYY-MM-DD)")
    member_id = member.get("id") or f"MBR-{_next_id(conn, 'members'):04d}"
    try:
        conn.execute(
            "INSERT INTO members (id, name, age, plan, risk_score, conditions_json, enrolled_on)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (member_id, name, age, plan, risk, json.dumps(conditions), enrolled),
        )
    except sqlite3.IntegrityError:
        raise StoreError(f"member {member_id} already exists")
    conn.commit()
    return get_member(conn, member_id)


def _next_id(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] + 1


def get_member(conn: sqlite3.Connection, member_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
    return _row_to_member(row) if row else None


def list_members(conn: sqlite3.Connection, plan: str | None = None) -> list[dict]:
    if plan is not None:
        rows = conn.execute(
            "SELECT * FROM members WHERE plan = ? ORDER BY id", (plan,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM members ORDER BY id").fetchall()
    return [_row_to_member(r) for r in rows]


def create_task(conn: sqlite3.Connection, member_id: str, task: dict) -> dict:
    if get_member(conn, member_id) is None:
        raise StoreError(f"member {member_id} does not exist")
    task_type = task.get("task_type")
    if task_type not in TASK_TYPES:
        raise StoreError(f"task_type must be one of {sorted(TASK_TYPES)}")
    due = task.get("due_date", "")
    try:
        date.fromisoformat(str(due))
    except ValueError:
        raise StoreError("due_date must be an ISO date (YYYY-MM-DD)")
    task_id = task.get("id") or f"TSK-{_next_id(conn, 'care_tasks'):04d}"
    now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    try:
        conn.execute(
            "INSERT INTO care_tasks (id, member_id, task_type, status, due_date, created_at, notes)"
            " VALUES (?, ?, ?, 'open', ?, ?, ?)",
            (task_id, member_id, task_type, str(due), now, str(task.get("notes", ""))),
        )
    except sqlite3.IntegrityError:
        raise StoreError(f"task {task_id} already exists")
    conn.commit()
    return get_task(conn, task_id)


def get_task(conn: sqlite3.Connection, task_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM care_tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row) if row else None


def list_tasks(
    conn: sqlite3.Connection,
    member_id: str | None = None,
    status: str | None = None,
) -> list[dict]:
    query = "SELECT * FROM care_tasks"
    clauses, params = [], []
    if member_id is not None:
        clauses.append("member_id = ?")
        params.append(member_id)
    if status is not None:
        if status not in TASK_STATUSES:
            raise StoreError(f"status must be one of {sorted(TASK_STATUSES)}")
        clauses.append("status = ?")
        params.append(status)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY due_date, id"
    return [dict(r) for r in conn.execute(query, params).fetchall()]


def transition_task(conn: sqlite3.Connection, task_id: str, new_status: str) -> dict:
    """Move a task through its state machine.

    open -> in_progress -> completed, and open/in_progress -> cancelled.
    completed and cancelled are terminal; any other move is rejected.
    """
    allowed = {
        "open": {"in_progress", "cancelled"},
        "in_progress": {"completed", "cancelled"},
        "completed": set(),
        "cancelled": set(),
    }
    task = get_task(conn, task_id)
    if task is None:
        raise StoreError(f"task {task_id} does not exist")
    if new_status not in TASK_STATUSES:
        raise StoreError(f"status must be one of {sorted(TASK_STATUSES)}")
    if new_status not in allowed[task["status"]]:
        raise StoreError(
            f"cannot move task from {task['status']} to {new_status}"
        )
    completed_at = (
        datetime.utcnow().isoformat(timespec="seconds") + "Z"
        if new_status == "completed"
        else None
    )
    conn.execute(
        "UPDATE care_tasks SET status = ?, completed_at = ? WHERE id = ?",
        (new_status, completed_at, task_id),
    )
    conn.commit()
    return get_task(conn, task_id)


def create_appointment(conn: sqlite3.Connection, member_id: str, appt: dict) -> dict:
    if get_member(conn, member_id) is None:
        raise StoreError(f"member {member_id} does not exist")
    appt_type = appt.get("appointment_type")
    if appt_type not in APPOINTMENT_TYPES:
        raise StoreError(
            f"appointment_type must be one of {sorted(APPOINTMENT_TYPES)}"
        )
    scheduled = str(appt.get("scheduled_at", ""))
    try:
        datetime.fromisoformat(scheduled.replace("Z", "+00:00"))
    except ValueError:
        raise StoreError("scheduled_at must be an ISO datetime")
    appt_id = appt.get("id") or f"APT-{_next_id(conn, 'appointments'):04d}"
    now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    try:
        conn.execute(
            "INSERT INTO appointments (id, member_id, appointment_type, status, scheduled_at, created_at)"
            " VALUES (?, ?, ?, 'scheduled', ?, ?)",
            (appt_id, member_id, appt_type, scheduled, now),
        )
    except sqlite3.IntegrityError:
        raise StoreError(f"appointment {appt_id} already exists")
    conn.commit()
    row = conn.execute(
        "SELECT * FROM appointments WHERE id = ?", (appt_id,)
    ).fetchone()
    return dict(row)


def list_appointments(conn: sqlite3.Connection, member_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM appointments WHERE member_id = ? ORDER BY scheduled_at",
        (member_id,),
    ).fetchall()
    return [dict(r) for r in rows]
