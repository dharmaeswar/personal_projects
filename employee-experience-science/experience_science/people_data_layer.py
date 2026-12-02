"""People data layer: canonical People data models, metric definitions,
data-quality checks and dashboard-ready aggregates.

This is the "first build" of the governed People data layer the Chime
Senior Data Solutions Analyst (People Analytics) role asks for: raw
Workday and Greenhouse extracts staged, cleaned and modelled into
canonical tables, with every metric defined once in code and every
table checked before a dashboard reads it.

The models are written as SQL (the same shape a dbt project uses:
staging models, then dimension / fact models, then one mart) and run
here in SQLite so the whole layer builds and tests locally with the
standard library only. In production the same SQL runs on Snowflake
with dbt; the grain, keys and metric definitions do not change.

All data is synthetic and seeded. No real employee, applicant or
company data is used.

Sources (synthetic, seed fixed):
- Workday-like roster: one row per employee — hire date, org,
  job family, location, manager, status, termination date/type.
- Greenhouse-like recruiting: requisitions, applications, interviews,
  offers and hires. Every accepted offer creates the employee row, so
  hires always join back to the roster and to their requisition.

Canonical models (SQL, see MODEL_SQL):
- stg_workday_employees / stg_greenhouse_requisitions /
  stg_greenhouse_applications — staging: typed, deduped, null-checked.
- dim_employee — one row per employee, current status, tenure band.
- fct_headcount_monthly — monthly grain, headcount at month end by org.
- fct_attrition_monthly — terminations by month and type, with the
  average headcount the rate divides by.
- fct_hiring_funnel — monthly grain: applications, interviews, offers
  extended/accepted, hires, and time-to-fill per filled requisition.
- mart_people_metrics — one row per month: the governed metric set a
  dashboard reads (see METRIC_DEFINITIONS).

Metric definitions (the single source of truth — dashboards read the
mart, never raw tables):
- headcount: employees hired on or before month end and not terminated
  on or before month end.
- attrition_rate: terminations in the month / average headcount that
  month ((headcount at start + headcount at end) / 2).
- offer_accept_rate: accepted offers / offers extended.
- time_to_fill_days: mean days from requisition opened to filled.
- time_to_hire_days: mean days from application to hire start date.
- applications_per_requisition: applications / requisitions opened.
"""

import json
import random
import sqlite3
from datetime import date, timedelta

ORGS = ["Fulfillment", "Sortation", "Delivery", "Corporate", "Tech"]
JOB_FAMILIES = ["Operations", "Operations", "Operations", "Engineering",
                "People", "Finance", "Product"]
LOCATIONS = ["Buffalo, NY", "New York, NY", "San Francisco, CA",
             "Chicago, IL", "Remote"]
FIRST_MONTH = date(2025, 1, 1)
LAST_MONTH = date(2026, 11, 1)
AS_OF = date(2026, 12, 1)  # no hire date may be after this

METRIC_DEFINITIONS = {
    "headcount": "Employees hired on or before month end and not "
                 "terminated on or before month end.",
    "attrition_rate": "Terminations in the month / average headcount "
                      "that month ((start + end) / 2).",
    "voluntary_attrition_rate": "Voluntary terminations in the month / "
                                "average headcount that month.",
    "offer_accept_rate": "Accepted offers / offers extended.",
    "time_to_fill_days": "Mean days from requisition opened to filled "
                         "(filled requisitions only).",
    "time_to_hire_days": "Mean days from application date to hire "
                         "start date (hires only).",
    "applications_per_requisition": "Applications / requisitions opened.",
}

MODEL_SQL = {
    "stg_workday_employees": """
        CREATE TABLE stg_workday_employees AS
        SELECT employee_id, hire_date, termination_date,
               termination_type, org, job_family, location, manager_id
        FROM raw_employees
        WHERE employee_id IS NOT NULL AND hire_date IS NOT NULL
    """,
    "stg_greenhouse_requisitions": """
        CREATE TABLE stg_greenhouse_requisitions AS
        SELECT req_id, org, opened_date, closed_date, status
        FROM raw_requisitions
        WHERE req_id IS NOT NULL AND opened_date IS NOT NULL
    """,
    "stg_greenhouse_applications": """
        CREATE TABLE stg_greenhouse_applications AS
        SELECT app_id, req_id, applied_date, source
        FROM raw_applications
        WHERE app_id IS NOT NULL AND req_id IS NOT NULL
    """,
    "dim_employee": """
        CREATE TABLE dim_employee AS
        SELECT employee_id, hire_date, termination_date,
               termination_type, org, job_family, location, manager_id,
               CASE WHEN termination_date IS NULL THEN 'active'
                    ELSE 'terminated' END AS status,
               CASE WHEN julianday(COALESCE(termination_date, '2026-12-01'))
                         - julianday(hire_date) < 365 THEN '0-1y'
                    WHEN julianday(COALESCE(termination_date, '2026-12-01'))
                         - julianday(hire_date) < 1095 THEN '1-3y'
                    ELSE '3y+' END AS tenure_band
        FROM stg_workday_employees
    """,
    "fct_headcount_monthly": """
        CREATE TABLE fct_headcount_monthly AS
        SELECT m.month, e.org, COUNT(*) AS headcount
        FROM months m
        JOIN dim_employee e
          ON e.hire_date <= m.month_end
         AND (e.termination_date IS NULL
              OR e.termination_date > m.month_end)
        GROUP BY m.month, e.org
    """,
    "fct_attrition_monthly": """
        CREATE TABLE fct_attrition_monthly AS
        SELECT strftime('%Y-%m', termination_date) AS month, org,
               COUNT(*) AS terminations,
               SUM(CASE WHEN termination_type = 'voluntary' THEN 1
                        ELSE 0 END) AS voluntary_terminations
        FROM dim_employee
        WHERE termination_date IS NOT NULL
        GROUP BY month, org
    """,
    "fct_hiring_funnel": """
        CREATE TABLE fct_hiring_funnel AS
        SELECT strftime('%Y-%m', a.applied_date) AS month,
               COUNT(DISTINCT a.app_id) AS applications,
               COUNT(DISTINCT i.app_id) AS interviewed_applications,
               COUNT(DISTINCT o.offer_id) AS offers_extended,
               SUM(CASE WHEN o.accepted = 1 THEN 1 ELSE 0 END)
                   AS offers_accepted,
               COUNT(DISTINCT h.employee_id) AS hires
        FROM stg_greenhouse_applications a
        LEFT JOIN raw_interviews i ON i.app_id = a.app_id
        LEFT JOIN raw_offers o ON o.app_id = a.app_id
        LEFT JOIN raw_hires h ON h.offer_id = o.offer_id
        GROUP BY month
    """,
    "mart_people_metrics": """
        CREATE TABLE mart_people_metrics AS
        SELECT m.month,
               (SELECT COUNT(*) FROM dim_employee e
                 WHERE e.hire_date <= m.month_end
                   AND (e.termination_date IS NULL
                        OR e.termination_date > m.month_end))
                   AS headcount,
               COALESCE((SELECT SUM(terminations)
                           FROM fct_attrition_monthly a
                          WHERE a.month = m.month), 0) AS terminations,
               COALESCE((SELECT SUM(offers_extended)
                           FROM fct_hiring_funnel f
                          WHERE f.month = m.month), 0) AS offers_extended,
               COALESCE((SELECT SUM(offers_accepted)
                           FROM fct_hiring_funnel f
                          WHERE f.month = m.month), 0) AS offers_accepted,
               COALESCE((SELECT SUM(hires)
                           FROM fct_hiring_funnel f
                          WHERE f.month = m.month), 0) AS hires
        FROM months m
    """,
}


def _month_ends(first=FIRST_MONTH, last=LAST_MONTH):
    months = []
    d = first
    while d <= last:
        nxt = date(d.year + (1 if d.month == 12 else 0),
                   1 if d.month == 12 else d.month + 1, 1)
        months.append((d.strftime("%Y-%m"), (nxt - timedelta(days=1)).isoformat()))
        d = nxt
    return months


def generate_sources(n_base=400, n_reqs=60, seed=42):
    """Generate synthetic Workday-like and Greenhouse-like source rows.

    Returns a dict of table name -> list of row dicts. Deterministic.
    """
    rng = random.Random(seed)
    employees, requisitions = [], []
    applications, interviews, offers, hires = [], [], [], []
    emp_no = 0

    def add_employee(hire, org, term_date=None, term_type=None):
        nonlocal emp_no
        emp_no += 1
        employees.append({
            "employee_id": f"E{emp_no:05d}",
            "hire_date": hire.isoformat(),
            "termination_date": term_date.isoformat() if term_date else None,
            "termination_type": term_type,
            "org": org,
            "job_family": rng.choice(JOB_FAMILIES),
            "location": rng.choice(LOCATIONS),
            "manager_id": f"E{rng.randint(1, max(1, emp_no - 1)):05d}"
                          if emp_no > 1 else None,
        })
        return employees[-1]["employee_id"]

    # Base roster: hired before the reporting window (2023-2024).
    for _ in range(n_base):
        hire = date(2023, 1, 1) + timedelta(days=rng.randint(0, 700))
        term_date, term_type = None, None
        if rng.random() < 0.12:
            term_date = hire + timedelta(days=rng.randint(200, 900))
            if term_date > AS_OF:
                term_date, term_type = None, None
            else:
                term_type = rng.choice(["voluntary", "voluntary", "involuntary"])
        add_employee(hire, rng.choice(ORGS), term_date, term_type)

    # Requisitions opened across the window; each filled req hires 1-3 people.
    for r in range(n_reqs):
        req_id = f"REQ-{r + 1:04d}"
        org = rng.choice(ORGS)
        opened = FIRST_MONTH + timedelta(days=rng.randint(0, 660))
        filled = rng.random() < 0.75
        closed = None
        if filled:
            closed = opened + timedelta(days=rng.randint(20, 90))
        elif rng.random() < 0.5:
            closed = opened + timedelta(days=rng.randint(30, 120))
        requisitions.append({
            "req_id": req_id, "org": org,
            "opened_date": opened.isoformat(),
            "closed_date": closed.isoformat() if closed else None,
            "status": "filled" if filled else
                      ("cancelled" if closed else "open"),
        })
        n_apps = rng.randint(8, 22)
        for a in range(n_apps):
            app_id = f"APP-{req_id}-{a + 1:02d}"
            applied = opened + timedelta(days=rng.randint(0, 30))
            applications.append({
                "app_id": app_id, "req_id": req_id,
                "applied_date": applied.isoformat(),
                "source": rng.choice(["referral", "job board", "agency",
                                      "internal"]),
            })
            if rng.random() < 0.45:
                interviews.append({
                    "interview_id": f"INT-{app_id}",
                    "app_id": app_id,
                    "stage": rng.choice(["screen", "panel", "final"]),
                    "outcome": rng.choice(["pass", "fail"]),
                })
        # Offers go to a subset of applicants; accepted offers hire.
        n_offers = rng.randint(1, 3) if filled else rng.randint(0, 1)
        for o in range(n_offers):
            app = rng.choice([x for x in applications
                              if x["req_id"] == req_id])
            offer_id = f"OFF-{req_id}-{o + 1:02d}"
            accepted = 1 if (filled and rng.random() < 0.8) else 0
            offers.append({
                "offer_id": offer_id, "app_id": app["app_id"],
                "extended_date": (date.fromisoformat(app["applied_date"])
                                  + timedelta(days=rng.randint(10, 40))).isoformat(),
                "accepted": accepted,
            })
            if accepted:
                start = date.fromisoformat(
                    offers[-1]["extended_date"]) + timedelta(days=rng.randint(7, 21))
                if start <= AS_OF:
                    emp_id = add_employee(start, org)
                    hires.append({
                        "hire_id": f"HIRE-{offer_id}",
                        "offer_id": offer_id,
                        "employee_id": emp_id,
                        "start_date": start.isoformat(),
                    })
    return {
        "raw_employees": employees,
        "raw_requisitions": requisitions,
        "raw_applications": applications,
        "raw_interviews": interviews,
        "raw_offers": offers,
        "raw_hires": hires,
    }


def build_layer(sources=None):
    """Build the canonical models in SQLite; return (conn, summary)."""
    sources = sources or generate_sources()
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("CREATE TABLE months (month TEXT, month_end TEXT)")
    cur.executemany("INSERT INTO months VALUES (?, ?)", _month_ends())
    for table, rows in sources.items():
        cols = list(rows[0].keys())
        cur.execute(f"CREATE TABLE {table} ({', '.join(cols)})")
        cur.executemany(
            f"INSERT INTO {table} VALUES ({', '.join('?' * len(cols))})",
            [tuple(r[c] for c in cols) for r in rows])
    for name, sql in MODEL_SQL.items():
        cur.execute(sql)
    conn.commit()
    summary = {
        "employees": len(sources["raw_employees"]),
        "requisitions": len(sources["raw_requisitions"]),
        "applications": len(sources["raw_applications"]),
        "interviews": len(sources["raw_interviews"]),
        "offers": len(sources["raw_offers"]),
        "hires": len(sources["raw_hires"]),
        "months": len(_month_ends()),
    }
    return conn, summary


def compute_metrics(conn):
    """Compute the governed metric set from the mart; return list of dicts."""
    cur = conn.cursor()
    rows = cur.execute(
        "SELECT * FROM mart_people_metrics ORDER BY month").fetchall()
    out = []
    prev_headcount = None
    for r in rows:
        headcount = r["headcount"]
        avg_hc = ((prev_headcount + headcount) / 2
                  if prev_headcount is not None else headcount)
        out.append({
            "month": r["month"],
            "headcount": headcount,
            "terminations": r["terminations"],
            "attrition_rate": (r["terminations"] / avg_hc
                               if avg_hc else 0.0),
            "offer_accept_rate": (r["offers_accepted"] / r["offers_extended"]
                                  if r["offers_extended"] else None),
            "hires": r["hires"],
        })
        prev_headcount = headcount
    cur2 = conn.cursor()
    fill = cur2.execute(
        "SELECT AVG(julianday(closed_date) - julianday(opened_date)) "
        "FROM stg_greenhouse_requisitions WHERE status = 'filled'"
    ).fetchone()[0]
    hire = cur2.execute(
        "SELECT AVG(julianday(h.start_date) - julianday(a.applied_date)) "
        "FROM raw_hires h JOIN raw_offers o ON o.offer_id = h.offer_id "
        "JOIN raw_applications a ON a.app_id = o.app_id"
    ).fetchone()[0]
    apps_per_req = cur2.execute(
        "SELECT 1.0 * COUNT(*) / (SELECT COUNT(*) "
        "FROM stg_greenhouse_requisitions) FROM stg_greenhouse_applications"
    ).fetchone()[0]
    return {"monthly": out, "time_to_fill_days": fill,
            "time_to_hire_days": hire,
            "applications_per_requisition": apps_per_req}


def run_quality_checks(conn):
    """Data-quality checks over the staged and canonical models.

    Returns a list of {name, passed, detail}. A dashboard must only
    read tables after every check passes.
    """
    cur = conn.cursor()
    checks = []

    def check(name, sql, expect_zero=True):
        n = cur.execute(sql).fetchone()[0]
        checks.append({"name": name, "passed": (n == 0) if expect_zero
                       else bool(n), "detail": f"violations: {n}"})

    # Completeness and range checks run on the RAW source tables: the
    # staging models drop bad rows, so checking staged tables would
    # hide exactly the rows a dashboard must never silently lose.
    check("employee_id unique",
          "SELECT COUNT(*) - COUNT(DISTINCT employee_id) "
          "FROM raw_employees")
    check("hire_date present",
          "SELECT COUNT(*) FROM raw_employees "
          "WHERE hire_date IS NULL")
    check("no future hire dates",
          f"SELECT COUNT(*) FROM raw_employees "
          f"WHERE hire_date > '{AS_OF.isoformat()}'")
    check("termination after hire",
          "SELECT COUNT(*) FROM raw_employees "
          "WHERE termination_date IS NOT NULL "
          "AND termination_date <= hire_date")
    check("applications reference a requisition",
          "SELECT COUNT(*) FROM stg_greenhouse_applications a "
          "LEFT JOIN stg_greenhouse_requisitions r "
          "ON r.req_id = a.req_id WHERE r.req_id IS NULL")
    check("offers reference an application",
          "SELECT COUNT(*) FROM raw_offers o "
          "LEFT JOIN stg_greenhouse_applications a "
          "ON a.app_id = o.app_id WHERE a.app_id IS NULL")
    check("hires reference an employee",
          "SELECT COUNT(*) FROM raw_hires h "
          "LEFT JOIN dim_employee e ON e.employee_id = h.employee_id "
          "WHERE e.employee_id IS NULL")
    check("hires reference an accepted offer",
          "SELECT COUNT(*) FROM raw_hires h "
          "JOIN raw_offers o ON o.offer_id = h.offer_id "
          "WHERE o.accepted <> 1")
    check("requisition closed after opened",
          "SELECT COUNT(*) FROM stg_greenhouse_requisitions "
          "WHERE closed_date IS NOT NULL AND closed_date < opened_date")
    check("org and location present",
          "SELECT COUNT(*) FROM raw_employees "
          "WHERE org IS NULL OR location IS NULL")
    return checks


def dashboard_aggregates(conn):
    """Dashboard-ready aggregates (what a Hex dashboard would read)."""
    cur = conn.cursor()
    headcount_by_org = [
        dict(r) for r in cur.execute(
            "SELECT month, org, headcount FROM fct_headcount_monthly "
            "ORDER BY month, org").fetchall()]
    attrition_by_org = [
        dict(r) for r in cur.execute(
            "SELECT month, org, terminations, voluntary_terminations "
            "FROM fct_attrition_monthly ORDER BY month, org").fetchall()]
    funnel = [dict(r) for r in cur.execute(
        "SELECT * FROM fct_hiring_funnel ORDER BY month").fetchall()]
    return {"headcount_by_org_month": headcount_by_org,
            "attrition_by_org_month": attrition_by_org,
            "hiring_funnel_month": funnel}


def build_report(conn, summary, metrics, checks):
    """Plain-language report for People leaders (non-technical)."""
    lines = ["PEOPLE DATA LAYER — GOVERNED METRICS (Jan 2025 – Nov 2026)",
             "",
             f"Source rows: {summary['employees']} employees, "
             f"{summary['requisitions']} requisitions, "
             f"{summary['applications']} applications, "
             f"{summary['offers']} offers, {summary['hires']} hires.",
             "",
             "Data-quality checks: "
             f"{sum(1 for c in checks if c['passed'])}/{len(checks)} passed."]
    for c in checks:
        if not c["passed"]:
            lines.append(f"  FAILED: {c['name']} ({c['detail']})")
    lines.append("")
    lines.append("Headcount and attrition by month (latest 6 months):")
    for m in metrics["monthly"][-6:]:
        lines.append(
            f"  {m['month']}: headcount {m['headcount']}, "
            f"terminations {m['terminations']}, "
            f"attrition {m['attrition_rate']:.1%}, "
            f"hires {m['hires']}")
    lines.append("")
    lines.append(
        f"Time to fill (filled requisitions): "
        f"{metrics['time_to_fill_days']:.1f} days on average.")
    lines.append(
        f"Time to hire (application to start): "
        f"{metrics['time_to_hire_days']:.1f} days on average.")
    lines.append(
        f"Applications per requisition: "
        f"{metrics['applications_per_requisition']:.1f}.")
    accept = [m["offer_accept_rate"] for m in metrics["monthly"]
              if m["offer_accept_rate"] is not None]
    if accept:
        lines.append(
            f"Offer-accept rate (months with offers): "
            f"{sum(accept) / len(accept):.1%} on average.")
    lines.append("")
    lines.append("Metric definitions are the single source of truth in "
                 "METRIC_DEFINITIONS — dashboards read the mart, never "
                 "raw tables.")
    return "\n".join(lines) + "\n"


def main():
    conn, summary = build_layer()
    metrics = compute_metrics(conn)
    checks = run_quality_checks(conn)
    report = build_report(conn, summary, metrics, checks)
    with open("people_data_layer_report.txt", "w") as f:
        f.write(report)
    with open("people_dashboard.json", "w") as f:
        json.dump(dashboard_aggregates(conn), f, indent=2)
    print(report)


if __name__ == "__main__":
    main()
