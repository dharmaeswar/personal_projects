"""SQL reconciliation: Python aggregates checked against SQL GROUP BY.

The SQL mirrors the SAS-style PROC SQL analysis a card-risk analyst runs
(SQLite is used here because SAS is not installed in this environment;
the queries are plain SQL and run unchanged against any SQL engine).
The run fails on any gap between the Python and SQL aggregates.
"""
import sqlite3

MONEY_TOLERANCE = 0.01
RATE_TOLERANCE = 1e-6


def load_into_sqlite(applications, decisions):
    """Load applications and decisions into an in-memory SQLite database."""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """CREATE TABLE applications (
            applicant_id TEXT PRIMARY KEY,
            segment TEXT,
            credit_score INTEGER,
            income REAL,
            dti REAL,
            utilization REAL,
            default_probability REAL,
            defaulted INTEGER
        )"""
    )
    conn.execute(
        """CREATE TABLE decisions (
            applicant_id TEXT PRIMARY KEY,
            approved INTEGER,
            credit_line REAL,
            apr REAL
        )"""
    )
    conn.executemany(
        "INSERT INTO applications VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                a["applicant_id"],
                a["segment"],
                a["credit_score"],
                a["income"],
                a["dti"],
                a["utilization"],
                a["default_probability"],
                1 if a["defaulted"] else 0,
            )
            for a in applications
        ],
    )
    conn.executemany(
        "INSERT INTO decisions VALUES (?, ?, ?, ?)",
        [
            (
                d["applicant_id"],
                1 if d["approved"] else 0,
                d["credit_line"],
                d["apr"] if d["apr"] is not None else 0.0,
            )
            for d in decisions
        ],
    )
    conn.commit()
    return conn


def sql_segment_aggregates(conn):
    """Segment aggregates straight from SQL GROUP BY."""
    rows = conn.execute(
        """SELECT a.segment,
                  COUNT(*) AS applications,
                  SUM(d.approved) AS approved,
                  SUM(CASE WHEN d.approved = 1 AND a.defaulted = 1 THEN 1 ELSE 0 END) AS defaults,
                  AVG(CASE WHEN d.approved = 1 THEN d.credit_line END) AS avg_line
             FROM applications a
             JOIN decisions d ON a.applicant_id = d.applicant_id
            GROUP BY a.segment
            ORDER BY a.segment"""
    ).fetchall()
    return {
        segment: {
            "applications": applications,
            "approved": approved,
            "defaults": defaults,
            "avg_credit_line": round(avg_line, 2) if avg_line is not None else 0.0,
        }
        for segment, applications, approved, defaults, avg_line in rows
    }


def check_aggregates(applications, decisions, segment_report):
    """Compare Python segment report against SQL; return gaps found.

    Returns a list of mismatch strings; empty means the two agree.
    """
    conn = load_into_sqlite(applications, decisions)
    try:
        sql = sql_segment_aggregates(conn)
    finally:
        conn.close()
    gaps = []
    for row in segment_report:
        s = sql.get(row["segment"])
        if s is None:
            gaps.append(f"{row['segment']}: missing from SQL results")
            continue
        if s["applications"] != row["applications"]:
            gaps.append(
                f"{row['segment']}: applications Python={row['applications']} SQL={s['applications']}"
            )
        if s["approved"] != row["approved"]:
            gaps.append(
                f"{row['segment']}: approved Python={row['approved']} SQL={s['approved']}"
            )
        if s["defaults"] != row["defaults"]:
            gaps.append(
                f"{row['segment']}: defaults Python={row['defaults']} SQL={s['defaults']}"
            )
        if abs(s["avg_credit_line"] - row["avg_credit_line"]) > MONEY_TOLERANCE:
            gaps.append(
                f"{row['segment']}: avg line Python={row['avg_credit_line']} SQL={s['avg_credit_line']}"
            )
    return gaps
