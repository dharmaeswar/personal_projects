"""Data-quality rules for inbound lab results.

Every inbound row passes six named rules. A row that fails any rule is
quarantined with the rule that caught it and never reaches the tables.
"""

from .store import LAB_RANGES

RULES = [
    "missing_value",
    "negative_value",
    "unknown_lab_code",
    "missing_subject",
    "duplicate_visit",
    "out_of_range_date",
]


def validate_lab_row(row, conn):
    """Return (ok, rule_or_None). `row` has visit_id, lab_code, value.

    Optional keys used by the planted-fault checks: `visit_date` for the
    date rule. `conn` is used for existence checks against seeded data.
    """
    value = row.get("value")
    if value is None:
        return False, "missing_value"
    if isinstance(value, (int, float)) and value < 0:
        return False, "negative_value"
    code = row.get("lab_code")
    if code not in LAB_RANGES:
        return False, "unknown_lab_code"
    visit_id = row.get("visit_id")
    visit = conn.execute(
        "SELECT visit_id, visit_date FROM visits WHERE visit_id = ?",
        (visit_id,)).fetchone()
    if visit is None:
        return False, "missing_subject"
    if row.get("visit_date") is not None and row["visit_date"] != visit["visit_date"]:
        return False, "out_of_range_date"
    existing = conn.execute(
        "SELECT 1 FROM lab_results WHERE visit_id = ? AND lab_code = ?",
        (visit_id, code)).fetchone()
    if existing is not None:
        return False, "duplicate_visit"
    return True, None


def quarantine(conn, source, rule, payload):
    conn.execute(
        "INSERT INTO quarantine (source, rule, payload) VALUES (?, ?, ?)",
        (source, rule, str(payload)))
    conn.commit()


def quarantine_summary(conn):
    rows = conn.execute(
        "SELECT rule, COUNT(*) AS n FROM quarantine GROUP BY rule ORDER BY rule"
    ).fetchall()
    return {r["rule"]: r["n"] for r in rows}
