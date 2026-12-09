"""Medicaid line-of-business reporting: regulatory and operational reports.

A Data & Reporting Analyst on a Medicaid managed-care team turns member
and claims data into the reports the state and the business actually read:
a monthly regulatory report (enrollment, claims and paid amounts by
category), an operational report (claims turnaround and pending aging),
an ad-hoc SQL query library for day-to-day business questions, and
SSRS-style report definitions (dataset SQL, parameters, grouping) for the
reports the team maintains. All data is synthetic and seeded
(random.Random(21)) so every run produces the same rows. Nothing here
uses real Medicaid, Aetna, CVS or Louisiana state data, and nothing
claims any affiliation with any real plan, state agency or company.

Planted faults (the validation layer must catch all of them):
  * CLM-0017: paid amount is negative.
  * CLM-0042: service month is missing (None).
  * CLM-0103: duplicate of CLM-0003 (same claim id, new row).
  * MBR-9999: enrollment end month is before the start month.
"""

import csv
import os
import random
import sqlite3

MONTHS = ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]
PARISHES = ["East Baton Rouge", "Orleans", "Jefferson", "Caddo",
            "St. Tammany"]
PROGRAMS = ["Medicaid Expansion", "TANF", "CHIP", "SSI-Disabled"]
CATEGORIES = ["Physician", "Inpatient", "Outpatient", "Pharmacy",
              "Behavioral Health"]

# Ad-hoc SQL query library: the day-to-day questions the business asks,
# as parameterized SQL against the claims + members tables. Parameters
# use :name placeholders and are bound by run_ad_hoc, never inlined.
AD_HOC_QUERIES = {
    "claims_by_category_month": (
        "SELECT month, category, COUNT(*) AS claims, "
        "ROUND(SUM(paid_amount), 2) AS paid_total FROM claims "
        "WHERE (:month IS NULL OR month = :month) "
        "GROUP BY month, category ORDER BY month, category"),
    "enrollment_by_parish": (
        "SELECT parish, COUNT(*) AS members FROM members "
        "WHERE start_month <= :month AND end_month >= :month "
        "GROUP BY parish ORDER BY members DESC"),
    "claims_turnaround": (
        "SELECT category, ROUND(AVG(turnaround_days), 1) AS avg_days, "
        "MAX(turnaround_days) AS max_days FROM claims "
        "WHERE (:category IS NULL OR category = :category) "
        "GROUP BY category ORDER BY category"),
    "top_members_by_paid": (
        "SELECT member_id, COUNT(*) AS claims, "
        "ROUND(SUM(paid_amount), 2) AS paid_total FROM claims "
        "GROUP BY member_id ORDER BY paid_total DESC LIMIT :limit"),
    "pending_claims_aging": (
        "SELECT CASE WHEN age_days <= 14 THEN '0-14 days' "
        "WHEN age_days <= 30 THEN '15-30 days' "
        "WHEN age_days <= 60 THEN '31-60 days' "
        "ELSE '60+ days' END AS bucket, COUNT(*) AS claims "
        "FROM claims WHERE paid_amount IS NULL "
        "GROUP BY bucket ORDER BY bucket"),
}

# SSRS-style report definitions: each report the team maintains, with its
# dataset SQL, parameters and grouping. These mirror what an SSRS report
# definition (RDL) carries; they are definitions, not a claim of SSRS
# deployment.
REPORT_DEFINITIONS = [
    {
        "report": "Monthly Regulatory Report — Enrollment and Claims",
        "purpose": "State-facing monthly roll-up: enrolled members, "
                   "claims and paid amounts by category.",
        "dataset_sql": "SELECT month, category, COUNT(*) AS claims, "
                       "ROUND(SUM(paid_amount), 2) AS paid_total "
                       "FROM claims GROUP BY month, category "
                       "ORDER BY month, category",
        "parameters": "month (optional, default all months)",
        "grouping": "month, then category",
        "schedule": "monthly, 5th business day",
    },
    {
        "report": "Operational Report — Claims Turnaround and Aging",
        "purpose": "Day-to-day operations: how fast claims are paid and "
                   "how many sit unpaid, by age bucket.",
        "dataset_sql": "SELECT category, ROUND(AVG(turnaround_days), 1) "
                       "AS avg_days, COUNT(*) AS claims FROM claims "
                       "WHERE turnaround_days IS NOT NULL "
                       "GROUP BY category ORDER BY category",
        "parameters": "category (optional, default all categories)",
        "grouping": "category",
        "schedule": "weekly",
    },
    {
        "report": "Enrollment by Parish",
        "purpose": "Market view: enrolled members by Louisiana parish "
                   "for a reporting month.",
        "dataset_sql": "SELECT parish, COUNT(*) AS members FROM members "
                       "WHERE start_month <= :month AND end_month >= :month "
                       "GROUP BY parish ORDER BY members DESC",
        "parameters": "month (required)",
        "grouping": "parish",
        "schedule": "monthly",
    },
]


def generate_members(seed=21):
    """Generate 120 synthetic Medicaid members plus 1 bad row."""
    rng = random.Random(seed)
    members = []
    for n in range(1, 121):
        start = rng.choice(MONTHS[:4])
        end = rng.choice(MONTHS[MONTHS.index(start):])
        members.append({
            "member_id": f"MBR-{n:04d}",
            "parish": PARISHES[(n - 1) % len(PARISHES)],
            "program": PROGRAMS[(n - 1) % len(PROGRAMS)],
            "start_month": start,
            "end_month": end,
        })
    # Planted fault: enrollment ends before it starts.
    members.append({
        "member_id": "MBR-9999",
        "parish": "Orleans",
        "program": "TANF",
        "start_month": "2026-08",
        "end_month": "2026-05",
    })
    return members


def generate_claims(seed=21):
    """Generate 300 synthetic claims, May-Oct 2026, plus 3 bad rows."""
    rng = random.Random(seed)
    claims = []
    n = 1
    for month in MONTHS:
        for _ in range(50):
            category = rng.choice(CATEGORIES)
            billed = round(rng.uniform(40.0, 4200.0), 2)
            paid = round(billed * rng.uniform(0.55, 0.95), 2)
            received = rng.randint(1, 5)
            turnaround = rng.randint(3, 45)
            claims.append({
                "claim_id": f"CLM-{n:04d}",
                "member_id": f"MBR-{rng.randint(1, 120):04d}",
                "month": month,
                "category": category,
                "billed_amount": billed,
                "paid_amount": paid,
                "received_day": received,
                "turnaround_days": turnaround,
                "age_days": None,
            })
            n += 1
    # Planted faults.
    claims[16]["paid_amount"] = -120.50
    claims[41]["month"] = None
    claims.append(dict(claims[2], claim_id="CLM-0003"))
    # Unpaid claims still in process, one per aging bucket.
    for idx, age in ((50, 10), (120, 25), (200, 45), (260, 75)):
        claims[idx]["paid_amount"] = None
        claims[idx]["turnaround_days"] = None
        claims[idx]["age_days"] = age
    return claims


def validate_members(members):
    """Split members into valid rows and an exception queue.

    A row is invalid when its enrollment end month is before its start
    month. Invalid rows are quarantined, never counted in any report.
    """
    valid, exceptions = [], []
    for m in members:
        if m["end_month"] < m["start_month"]:
            exceptions.append({"row_id": m["member_id"],
                               "check": "end_before_start",
                               "detail": f"start={m['start_month']}, "
                                         f"end={m['end_month']}"})
        else:
            valid.append(m)
    return valid, exceptions


def validate_claims(claims):
    """Split claims into valid rows and an exception queue.

    A row is invalid when its paid amount is negative, its service month
    is missing, or its claim id duplicates an earlier row. Invalid rows
    are quarantined, never counted in any report.
    """
    valid, exceptions = [], []
    seen = set()
    for c in claims:
        if c["claim_id"] in seen:
            exceptions.append({"row_id": c["claim_id"],
                               "check": "duplicate_claim_id",
                               "detail": "claim id already seen"})
        elif c["month"] is None:
            exceptions.append({"row_id": c["claim_id"],
                               "check": "missing_service_month",
                               "detail": "service month is missing"})
        elif c["paid_amount"] is not None and c["paid_amount"] < 0:
            exceptions.append({"row_id": c["claim_id"],
                               "check": "negative_paid_amount",
                               "detail": f"paid_amount={c['paid_amount']}"})
        else:
            valid.append(c)
            seen.add(c["claim_id"])
    return valid, exceptions


def open_memory_db(members, claims):
    """Load valid members and claims into an in-memory SQLite database."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE members (member_id TEXT, parish TEXT, "
                 "program TEXT, start_month TEXT, end_month TEXT)")
    conn.execute("CREATE TABLE claims (claim_id TEXT, member_id TEXT, "
                 "month TEXT, category TEXT, billed_amount REAL, "
                 "paid_amount REAL, received_day INTEGER, "
                 "turnaround_days INTEGER, age_days INTEGER)")
    conn.executemany(
        "INSERT INTO members VALUES (:member_id, :parish, :program, "
        ":start_month, :end_month)", members)
    conn.executemany(
        "INSERT INTO claims VALUES (:claim_id, :member_id, :month, "
        ":category, :billed_amount, :paid_amount, :received_day, "
        ":turnaround_days, :age_days)", claims)
    return conn


def regulatory_report(valid_claims):
    """Monthly regulatory roll-up: claims and paid totals by month/category.

    Computed independently in Python and in SQL; the two must agree.
    Returns (rows, mismatches) where a mismatch is a Python/SQL
    disagreement larger than 0.01.
    """
    agg = {}
    for c in valid_claims:
        key = (c["month"], c["category"])
        a = agg.setdefault(key, {"claims": 0, "paid_total": 0.0})
        a["claims"] += 1
        a["paid_total"] += c["paid_amount"] or 0.0
    rows = [{"month": m, "category": cat, "claims": a["claims"],
             "paid_total": round(a["paid_total"], 2)}
            for (m, cat), a in sorted(agg.items())]
    conn = open_memory_db([], valid_claims)
    sql_rows = conn.execute(
        "SELECT month, category, COUNT(*), ROUND(SUM(paid_amount), 2) "
        "FROM claims GROUP BY month, category ORDER BY month, category"
    ).fetchall()
    conn.close()
    mismatches = []
    for row, sql in zip(rows, sql_rows):
        if (row["month"], row["category"], row["claims"]) != sql[:3] or \
                abs(row["paid_total"] - sql[3]) > 0.01:
            mismatches.append(f"{row['month']} {row['category']}: "
                              f"python={row} sql={sql}")
    if len(rows) != len(sql_rows):
        mismatches.append(f"row count python={len(rows)} sql={len(sql_rows)}")
    return rows, mismatches


def operational_report(valid_claims):
    """Operational report: turnaround and unpaid aging by category.

    Paid claims report average and maximum turnaround days; unpaid claims
    (paid_amount None) are bucketed by age. Returns (rows, aging_rows).
    """
    agg = {}
    for c in valid_claims:
        if c["paid_amount"] is None:
            continue
        a = agg.setdefault(c["category"], {"claims": 0, "turnaround": 0,
                                           "max_days": 0})
        a["claims"] += 1
        a["turnaround"] += c["turnaround_days"]
        a["max_days"] = max(a["max_days"], c["turnaround_days"])
    rows = [{"category": cat,
             "claims": a["claims"],
             "avg_turnaround_days": round(a["turnaround"] / a["claims"], 1)
             if a["claims"] else 0.0,
             "max_turnaround_days": a["max_days"]}
            for cat, a in sorted(agg.items())]
    buckets = {"0-14 days": 0, "15-30 days": 0, "31-60 days": 0,
               "60+ days": 0}
    for c in valid_claims:
        if c["paid_amount"] is not None or c["age_days"] is None:
            continue
        if c["age_days"] <= 14:
            buckets["0-14 days"] += 1
        elif c["age_days"] <= 30:
            buckets["15-30 days"] += 1
        elif c["age_days"] <= 60:
            buckets["31-60 days"] += 1
        else:
            buckets["60+ days"] += 1
    aging_rows = [{"bucket": b, "claims": buckets[b]} for b in buckets]
    return rows, aging_rows


def run_ad_hoc(conn, name, params=None):
    """Run one named ad-hoc query with bound parameters (never inlined)."""
    if name not in AD_HOC_QUERIES:
        raise KeyError(f"unknown ad-hoc query: {name}")
    return conn.execute(AD_HOC_QUERIES[name], params or {}).fetchall()


def validate_report_definitions(conn):
    """Check every SSRS-style report definition's SQL runs cleanly.

    Returns a list of definition names whose dataset SQL fails.
    """
    failures = []
    for d in REPORT_DEFINITIONS:
        try:
            params = {"month": MONTHS[-1]} if ":month" in d["dataset_sql"] else {}
            conn.execute(d["dataset_sql"], params).fetchall()
        except Exception as exc:  # noqa: BLE001 - report the failure
            failures.append(f"{d['report']}: {exc}")
    return failures


def build_stakeholder_summary(reg_rows, op_rows, exceptions):
    """Plain-language stakeholder summary of the Medicaid reports."""
    lines = ["Medicaid Line of Business — Reporting Summary (May–Oct 2026)",
             "All figures use valid rows only; invalid rows are quarantined "
             "and excluded from every report.",
             ""]
    total_claims = sum(r["claims"] for r in reg_rows)
    total_paid = sum(r["paid_total"] for r in reg_rows)
    if not total_claims:
        lines.append("Insufficient data — no valid claims to report.")
        return "\n".join(lines) + "\n"
    lines.append(
        f"{total_claims} valid claims across {len(MONTHS)} months; "
        f"${total_paid:,.2f} paid in total.")
    by_cat = {}
    for r in reg_rows:
        by_cat[r["category"]] = by_cat.get(r["category"], 0.0) + r["paid_total"]
    top_cat = max(by_cat, key=by_cat.get)
    lines.append(
        f"Largest paid category: {top_cat} at ${by_cat[top_cat]:,.2f} "
        f"({by_cat[top_cat] / total_paid * 100:.1f}% of paid dollars).")
    slowest = max(op_rows, key=lambda r: r["avg_turnaround_days"])
    lines.append(
        f"Slowest category to pay: {slowest['category']} at "
        f"{slowest['avg_turnaround_days']:.1f} days on average "
        f"(max {slowest['max_turnaround_days']} days) — the first place "
        "to look when turnaround slips.")
    lines.append(
        f"Data quality: {len(exceptions)} invalid rows quarantined "
        "(negative paid amount, missing service month, duplicate claim, "
        "or enrollment ending before it starts) and excluded from every "
        "figure above.")
    return "\n".join(lines) + "\n"


def write_outputs(out_dir, reg_rows, op_rows, aging_rows, summary):
    """Write the Medicaid report CSVs, definitions and summary."""
    os.makedirs(out_dir, exist_ok=True)
    reg_path = os.path.join(out_dir, "medicaid_regulatory_report.csv")
    with open(reg_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["month", "category", "claims",
                                          "paid_total"])
        w.writeheader()
        for row in reg_rows:
            w.writerow(row)
    op_path = os.path.join(out_dir, "medicaid_operational_report.csv")
    with open(op_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["category", "claims",
                                          "avg_turnaround_days",
                                          "max_turnaround_days"])
        w.writeheader()
        for row in op_rows:
            w.writerow(row)
    def_path = os.path.join(out_dir, "medicaid_report_definitions.csv")
    with open(def_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["report", "purpose", "parameters",
                                          "grouping", "schedule"])
        w.writeheader()
        for d in REPORT_DEFINITIONS:
            w.writerow({k: d[k] for k in
                        ["report", "purpose", "parameters", "grouping",
                         "schedule"]})
    summary_path = os.path.join(out_dir, "medicaid_stakeholder_summary.txt")
    with open(summary_path, "w") as f:
        f.write(summary)
    return ["medicaid_regulatory_report.csv",
            "medicaid_operational_report.csv",
            "medicaid_report_definitions.csv",
            "medicaid_stakeholder_summary.txt"]
