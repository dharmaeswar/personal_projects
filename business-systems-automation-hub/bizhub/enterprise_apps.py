"""Enterprise application transaction layer (Oracle Application SWE 1, req 351466).

Models the shape of enterprise business-application work in Python + SQL:
application records across business modules (procurement, finance, HR),
a guarded approval workflow, segregation of duties, idempotent submission,
an append-only audit trail, and SQL reporting queries -- all over SQLite
(standard library). Synthetic data only; no Oracle system, Oracle Database,
or customer data is involved, and no Oracle product experience is claimed.
"""
from __future__ import annotations
import sqlite3

MODULES = {"procurement", "finance", "hr", "supply_chain"}
TRANSITIONS = {
    "DRAFT": {"SUBMITTED", "CANCELLED"},
    "SUBMITTED": {"APPROVED", "REJECTED", "CANCELLED"},
    "APPROVED": {"POSTED"},
    "REJECTED": {"DRAFT"},
    "POSTED": set(),
    "CANCELLED": set(),
}

class AppError(Exception):
    def __init__(self, status, message):
        super().__init__(message); self.status = status; self.message = message

class EnterpriseAppService:
    """SQL-backed business-application records with workflow + audit."""
    def __init__(self, db_path=":memory:"):
        self.db = sqlite3.connect(db_path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS app_records (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          module TEXT NOT NULL, record_type TEXT NOT NULL,
          title TEXT NOT NULL, amount_cents INTEGER NOT NULL CHECK(amount_cents>=0),
          requester TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'DRAFT',
          idempotency_key TEXT UNIQUE);
        CREATE TABLE IF NOT EXISTS audit_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          record_id INTEGER NOT NULL, actor TEXT NOT NULL,
          action TEXT NOT NULL, from_status TEXT, to_status TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_records_module_status
          ON app_records(module, status);
        """)
        self.db.commit()

    def _audit(self, rid, actor, action, frm, to):
        self.db.execute(
            "INSERT INTO audit_log(record_id,actor,action,from_status,to_status)"
            " VALUES (?,?,?,?,?)", (rid, actor, action, frm, to))

    def create_record(self, module, record_type, title, amount_cents,
                      requester, idempotency_key=None):
        if module not in MODULES:
            raise AppError(422, f"unknown module: {module}")
        if not record_type or not title or not requester:
            raise AppError(422, "record_type, title and requester are required")
        if not isinstance(amount_cents, int) or amount_cents < 0:
            raise AppError(422, "amount_cents must be a non-negative integer")
        if idempotency_key:
            row = self.db.execute(
                "SELECT * FROM app_records WHERE idempotency_key=?",
                (idempotency_key,)).fetchone()
            if row:
                return dict(row)  # replay: original record, no duplicate
        cur = self.db.execute(
            "INSERT INTO app_records(module,record_type,title,amount_cents,"
            "requester,idempotency_key) VALUES (?,?,?,?,?,?)",
            (module, record_type, title, amount_cents, requester, idempotency_key))
        rid = cur.lastrowid
        self._audit(rid, requester, "create", None, "DRAFT")
        self.db.commit()
        return self.get_record(rid)

    def get_record(self, rid):
        row = self.db.execute("SELECT * FROM app_records WHERE id=?",
                              (rid,)).fetchone()
        if row is None:
            raise AppError(404, f"record {rid} not found")
        return dict(row)

    def transition(self, rid, to_status, actor):
        rec = self.get_record(rid)
        if to_status not in TRANSITIONS.get(rec["status"], set()):
            raise AppError(409, f"cannot move {rec['status']} -> {to_status}")
        if to_status in ("APPROVED", "REJECTED") and actor == rec["requester"]:
            raise AppError(403, "approver must differ from requester")
        self.db.execute("UPDATE app_records SET status=? WHERE id=?",
                        (to_status, rid))
        self._audit(rid, actor, "transition", rec["status"], to_status)
        self.db.commit()
        return self.get_record(rid)

    def search(self, module=None, status=None, min_amount_cents=None):
        sql = "SELECT * FROM app_records WHERE 1=1"; args = []
        if module: sql += " AND module=?"; args.append(module)
        if status: sql += " AND status=?"; args.append(status)
        if min_amount_cents is not None:
            sql += " AND amount_cents>=?"; args.append(min_amount_cents)
        sql += " ORDER BY id"
        return [dict(r) for r in self.db.execute(sql, args)]

    def module_summary(self):
        """SQL aggregate: count + total amount per module and status."""
        rows = self.db.execute(
            "SELECT module, status, COUNT(*) AS n, SUM(amount_cents) AS total"
            " FROM app_records GROUP BY module, status ORDER BY module, status")
        return [dict(r) for r in rows]

    def audit_trail(self, rid):
        self.get_record(rid)
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM audit_log WHERE record_id=? ORDER BY id", (rid,))]

    def handle(self, method, path, body=None):
        """REST-style dispatch returning (status, payload), no exceptions."""
        body = body or {}
        try:
            parts = [p for p in path.split("/") if p]
            if method == "POST" and parts == ["records"]:
                rec = self.create_record(
                    body.get("module"), body.get("record_type"),
                    body.get("title"), body.get("amount_cents"),
                    body.get("requester"), body.get("idempotency_key"))
                return 201, rec
            if method == "GET" and parts == ["records"]:
                return 200, {"records": self.search(
                    body.get("module"), body.get("status"),
                    body.get("min_amount_cents"))}
            if method == "GET" and parts == ["summary"]:
                return 200, {"summary": self.module_summary()}
            if len(parts) == 2 and parts[0] == "records" and method == "GET":
                return 200, self.get_record(int(parts[1]))
            if (len(parts) == 3 and parts[0] == "records"
                    and parts[2] == "transition" and method == "POST"):
                return 200, self.transition(int(parts[1]),
                                            body.get("to_status"),
                                            body.get("actor"))
            return 404, {"error": f"no route {method} {path}"}
        except AppError as e:
            return e.status, {"error": e.message}
        except (ValueError, TypeError):
            return 400, {"error": "bad request"}
