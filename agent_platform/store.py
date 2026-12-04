"""SQLite persistence for agents, runs and workflow checkpoints.

The store is the durability layer: every run step is written as it
completes, so a crashed or failed workflow can resume from its last
checkpointed step. The production schema is PostgreSQL (schema.sql); this
module uses the same table shapes on SQLite for offline runs.
"""
from __future__ import annotations

import json
import sqlite3


class RunStore:
    def __init__(self, path: str = ":memory:") -> None:
        # check_same_thread=False: the HTTP service handles requests on
        # worker threads while the store is created on the main thread.
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, kind TEXT, "
            "target_id TEXT, tenant TEXT, status TEXT, answer TEXT)")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS run_steps (run_id TEXT, step_name TEXT, "
            "status TEXT, output TEXT, attempts INTEGER, "
            "PRIMARY KEY (run_id, step_name))")
        self._conn.commit()

    def save_run(self, run_id: str, kind: str, target_id: str, tenant: str,
                 status: str, answer: str = "") -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, kind, target_id, tenant, status, answer))
        self._conn.commit()

    def save_step(self, run_id: str, step_name: str, status: str,
                  output: str, attempts: int) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO run_steps VALUES (?, ?, ?, ?, ?)",
            (run_id, step_name, status, output, attempts))
        self._conn.commit()

    def load_run(self, run_id: str) -> dict[str, object] | None:
        row = self._conn.execute(
            "SELECT run_id, kind, target_id, tenant, status, answer FROM runs "
            "WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        steps = self._conn.execute(
            "SELECT step_name, status, output, attempts FROM run_steps "
            "WHERE run_id = ? ORDER BY rowid", (run_id,)).fetchall()
        return {"run_id": row[0], "kind": row[1], "target_id": row[2],
                "tenant": row[3], "status": row[4], "answer": row[5],
                "steps": [{"step_name": s[0], "status": s[1], "output": s[2],
                           "attempts": s[3]} for s in steps]}

    def completed_steps(self, run_id: str) -> list[str]:
        rows = self._conn.execute(
            "SELECT step_name FROM run_steps WHERE run_id = ? AND status = 'succeeded'",
            (run_id,)).fetchall()
        return [r[0] for r in rows]

    def to_json(self, run_id: str) -> str:
        run = self.load_run(run_id)
        return json.dumps(run, indent=2) if run else "{}"
