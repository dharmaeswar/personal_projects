"""UIAM-style permissions service model (Procore update, Dec 15, 2026).

Models the backend shape of a product permissions platform: reusable
permission templates, bulk assignment of a template to many users on a
project, an authorization check API backed by a relational store
(SQLite) with indexes on the hot lookup path, feature-flag hygiene
(stale-flag detection), and observability (structured log lines,
trace spans, and counters) for every authorization decision.

Single-process and local: SQLite stands in for the production
relational database, no real product, user, or company system is
contacted, and all data is synthetic. Written in Python; the posting's
Ruby on Rails / Go stack is not claimed.
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field


@dataclass
class PermissionTemplate:
    """A named bundle of (resource, action) grants, e.g. 'project-admin'."""

    name: str
    grants: set[tuple[str, str]] = field(default_factory=set)

    def add(self, resource: str, action: str) -> None:
        if not resource or not action:
            raise ValueError("resource and action are required")
        self.grants.add((resource, action))


@dataclass
class BulkResult:
    assigned: list[str]
    already_assigned: list[str]
    failed: dict[str, str]


class PermissionsStore:
    """Relational store for templates, assignments, and authz checks.

    The authorization hot path is (user_id, project_id, resource,
    action); a composite index covers it so checks stay index lookups
    as assignment volume grows. ``explain_check`` exposes the query
    plan so a missing index is visible instead of silent.
    """

    def __init__(self, db_path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(db_path)
        self.conn.executescript(
            """
            CREATE TABLE templates (name TEXT PRIMARY KEY);
            CREATE TABLE template_grants (
                template TEXT, resource TEXT, action TEXT,
                PRIMARY KEY (template, resource, action));
            CREATE TABLE assignments (
                user_id TEXT, project_id TEXT, template TEXT,
                PRIMARY KEY (user_id, project_id, template));
            CREATE TABLE effective_grants (
                user_id TEXT, project_id TEXT, resource TEXT, action TEXT,
                PRIMARY KEY (user_id, project_id, resource, action));
            CREATE INDEX idx_effective_lookup
                ON effective_grants (user_id, project_id, resource, action);
            CREATE INDEX idx_assignments_project
                ON assignments (project_id, template);
            """
        )
        self.decisions = {"allow": 0, "deny": 0}
        self.log: list[dict] = []
        self.spans: list[dict] = []

    # -- templates -----------------------------------------------------
    def create_template(self, template: PermissionTemplate) -> None:
        if not template.grants:
            raise ValueError("template needs at least one grant")
        with self.conn:
            self.conn.execute(
                "INSERT INTO templates VALUES (?)", (template.name,))
            self.conn.executemany(
                "INSERT INTO template_grants VALUES (?, ?, ?)",
                [(template.name, r, a) for r, a in sorted(template.grants)])

    def template_grants(self, name: str) -> set[tuple[str, str]]:
        rows = self.conn.execute(
            "SELECT resource, action FROM template_grants WHERE template=?",
            (name,)).fetchall()
        if not rows:
            raise KeyError(f"unknown template: {name}")
        return {(r, a) for r, a in rows}

    # -- assignment ----------------------------------------------------
    def assign(self, user_id: str, project_id: str, template: str) -> bool:
        """Assign one user; returns False if already assigned (idempotent)."""
        grants = self.template_grants(template)
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO assignments VALUES (?, ?, ?)",
            (user_id, project_id, template))
        if cur.rowcount == 0:
            self.conn.commit()
            return False
        with self.conn:
            self.conn.executemany(
                "INSERT OR IGNORE INTO effective_grants VALUES (?, ?, ?, ?)",
                [(user_id, project_id, r, a) for r, a in sorted(grants)])
        return True

    def bulk_assign(self, user_ids: list[str], project_id: str,
                    template: str) -> BulkResult:
        """Bulk-assign a template; per-user failures never abort the batch."""
        result = BulkResult([], [], {})
        for user_id in user_ids:
            try:
                if not user_id:
                    raise ValueError("empty user_id")
                if self.assign(user_id, project_id, template):
                    result.assigned.append(user_id)
                else:
                    result.already_assigned.append(user_id)
            except Exception as exc:  # report, keep going
                result.failed[user_id] = str(exc)
        return result

    def revoke(self, user_id: str, project_id: str, template: str) -> None:
        """Remove an assignment and rebuild the user's effective grants
        from any remaining templates on the project (no stale grants)."""
        with self.conn:
            self.conn.execute(
                "DELETE FROM assignments WHERE user_id=? AND project_id=?"
                " AND template=?", (user_id, project_id, template))
            self.conn.execute(
                "DELETE FROM effective_grants WHERE user_id=? AND project_id=?",
                (user_id, project_id))
            remaining = self.conn.execute(
                "SELECT template FROM assignments WHERE user_id=?"
                " AND project_id=?", (user_id, project_id)).fetchall()
            for (name,) in remaining:
                self.conn.executemany(
                    "INSERT OR IGNORE INTO effective_grants VALUES (?, ?, ?, ?)",
                    [(user_id, project_id, r, a)
                     for r, a in sorted(self.template_grants(name))])

    # -- authorization check (the hot API path) ------------------------
    def check(self, user_id: str, project_id: str, resource: str,
              action: str) -> bool:
        """Default-deny authorization check with log + span + counter."""
        start = time.perf_counter()
        row = self.conn.execute(
            "SELECT 1 FROM effective_grants WHERE user_id=? AND project_id=?"
            " AND resource=? AND action=?",
            (user_id, project_id, resource, action)).fetchone()
        allowed = row is not None
        self.decisions["allow" if allowed else "deny"] += 1
        entry = {"event": "authz_check", "user_id": user_id,
                 "project_id": project_id, "resource": resource,
                 "action": action, "allowed": allowed}
        self.log.append(entry)
        self.spans.append({"name": "permissions.check", **entry,
                           "duration_ms": round(
                               (time.perf_counter() - start) * 1000, 3)})
        return allowed

    def explain_check(self) -> str:
        rows = self.conn.execute(
            "EXPLAIN QUERY PLAN SELECT 1 FROM effective_grants"
            " WHERE user_id=? AND project_id=? AND resource=? AND action=?",
            ("u", "p", "r", "a")).fetchall()
        return " | ".join(str(r[-1]) for r in rows)

    def project_users(self, project_id: str, template: str) -> list[str]:
        rows = self.conn.execute(
            "SELECT user_id FROM assignments WHERE project_id=?"
            " AND template=? ORDER BY user_id",
            (project_id, template)).fetchall()
        return [r[0] for r in rows]


@dataclass
class FeatureFlag:
    name: str
    enabled: bool
    created_day: int
    last_evaluated_day: int


def stale_flags(flags: list[FeatureFlag], today: int,
                max_age_days: int = 90, idle_days: int = 30) -> list[str]:
    """Flags old enough and unevaluated long enough to remove safely."""
    return sorted(f.name for f in flags
                  if today - f.created_day > max_age_days
                  and today - f.last_evaluated_day > idle_days)


def flaky_tests(history: dict[str, list[bool]],
                min_runs: int = 5) -> list[str]:
    """Tests with both passes and failures in recent history (flaky),
    excluding consistently failing tests, which are real defects."""
    return sorted(name for name, runs in history.items()
                  if len(runs) >= min_runs and any(runs) and not all(runs))


def demo() -> dict:
    store = PermissionsStore()
    admin = PermissionTemplate("project-admin")
    for resource, action in [("project", "edit"), ("budget", "approve"),
                             ("user", "invite")]:
        admin.add(resource, action)
    viewer = PermissionTemplate("project-viewer")
    viewer.add("project", "view")
    store.create_template(admin)
    store.create_template(viewer)
    bulk = store.bulk_assign(["u1", "u2", "u2", ""], "proj-1",
                             "project-admin")
    checks = [store.check("u1", "proj-1", "budget", "approve"),
              store.check("u1", "proj-1", "budget", "delete"),
              store.check("u9", "proj-1", "project", "edit")]
    return {"assigned": bulk.assigned,
            "already_assigned": bulk.already_assigned,
            "failed": bulk.failed, "checks": checks,
            "decisions": store.decisions,
            "plan_uses_index": "INDEX" in store.explain_check().upper(),
            "log_lines": [json.dumps(e, sort_keys=True) for e in store.log]}


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2, sort_keys=True))
