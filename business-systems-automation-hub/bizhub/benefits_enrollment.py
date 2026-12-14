"""Synthetic benefits-enrollment application layer (Python + SQLite SQL).

Models application development/API integration/automation shape: enrollment
records, guarded status workflow, idempotent submission, SQL reporting, audit.
No .NET/C#, AWS, Unum, Colonial Life, or real benefits data is claimed.
"""
import sqlite3

PLANS = {"dental", "vision", "life", "disability"}
TRANSITIONS = {"DRAFT": {"SUBMITTED", "CANCELLED"},
               "SUBMITTED": {"APPROVED", "REJECTED"},
               "APPROVED": {"ENROLLED"}, "REJECTED": {"DRAFT"},
               "ENROLLED": set(), "CANCELLED": set()}

class EnrollmentError(Exception):
    def __init__(self, status, message):
        super().__init__(message); self.status = status; self.message = message

class BenefitsEnrollmentService:
    def __init__(self):
        self.db = sqlite3.connect(":memory:"); self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE enrollments(id INTEGER PRIMARY KEY AUTOINCREMENT,
          employee_ref TEXT NOT NULL, plan TEXT NOT NULL, premium_cents INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'DRAFT', idempotency_key TEXT UNIQUE);
        CREATE TABLE audit(id INTEGER PRIMARY KEY AUTOINCREMENT, enrollment_id INTEGER,
          actor TEXT, action TEXT, from_status TEXT, to_status TEXT);
        CREATE INDEX idx_enroll_plan_status ON enrollments(plan,status);
        """); self.db.commit()

    def _audit(self, eid, actor, action, frm, to):
        self.db.execute("INSERT INTO audit(enrollment_id,actor,action,from_status,to_status) VALUES(?,?,?,?,?)",
                        (eid, actor, action, frm, to))

    def create(self, employee_ref, plan, premium_cents, actor, idempotency_key=None):
        if plan not in PLANS: raise EnrollmentError(422, f"unknown plan: {plan}")
        if not employee_ref or not actor: raise EnrollmentError(422, "employee_ref and actor required")
        if not isinstance(premium_cents, int) or premium_cents < 0:
            raise EnrollmentError(422, "premium_cents must be non-negative integer")
        if idempotency_key:
            row = self.db.execute("SELECT * FROM enrollments WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if row: return dict(row)
        cur = self.db.execute("INSERT INTO enrollments(employee_ref,plan,premium_cents,idempotency_key) VALUES(?,?,?,?)",
                              (employee_ref, plan, premium_cents, idempotency_key))
        self._audit(cur.lastrowid, actor, "create", None, "DRAFT"); self.db.commit()
        return self.get(cur.lastrowid)

    def get(self, eid):
        row = self.db.execute("SELECT * FROM enrollments WHERE id=?", (eid,)).fetchone()
        if row is None: raise EnrollmentError(404, f"enrollment {eid} not found")
        return dict(row)

    def transition(self, eid, to_status, actor):
        current = self.get(eid)
        if to_status not in TRANSITIONS.get(current["status"], set()):
            raise EnrollmentError(409, f"cannot move {current['status']} -> {to_status}")
        self.db.execute("UPDATE enrollments SET status=? WHERE id=?", (to_status, eid))
        self._audit(eid, actor, "transition", current["status"], to_status); self.db.commit()
        return self.get(eid)

    def report(self):
        rows = self.db.execute("""SELECT plan,status,COUNT(*) n,SUM(premium_cents) total
                                  FROM enrollments GROUP BY plan,status ORDER BY plan,status""").fetchall()
        return [dict(r) for r in rows]

    def dispatch(self, method, path, payload):
        try:
            if (method, path) == ("POST", "/api/enrollments"):
                return 201, self.create(payload.get("employee_ref"), payload.get("plan"),
                                        payload.get("premium_cents"), payload.get("actor"),
                                        payload.get("idempotency_key"))
            if (method, path) == ("GET", "/api/enrollments/report"):
                return 200, {"report": self.report()}
            parts = path.strip("/").split("/")
            if method == "POST" and len(parts) == 4 and parts[:2] == ["api", "enrollments"] and parts[3] == "transition":
                return 200, self.transition(int(parts[2]), payload.get("to_status"), payload.get("actor"))
            if method == "GET" and len(parts) == 3 and parts[:2] == ["api", "enrollments"]:
                return 200, self.get(int(parts[2]))
            return 404, {"error": "not found"}
        except EnrollmentError as exc:
            return exc.status, {"error": exc.message}
        except (TypeError, ValueError):
            return 422, {"error": "invalid id"}
