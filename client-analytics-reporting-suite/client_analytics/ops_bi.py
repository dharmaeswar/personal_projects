"""Operations BI delivery layer: Power BI / Tableau / Excel-ready outputs.

Added Dec 10, 2026 for a Data Analyst (hybrid) role asking for Power BI,
Tableau and Excel, with SQL, DAX, Azure and Databricks preferred.

All data is synthetic and seeded. Nothing here drives a real Power BI,
Tableau, Azure or Databricks service: the module produces the artefacts
those tools consume -- a star schema, a DAX measures catalogue, a
Tableau-style workbook spec, Databricks (Spark SQL) view definitions and
Excel-ready CSVs -- and proves the numbers reconcile in Python and SQL
before any dashboard sees them. Defective rows are quarantined with
named reasons, never silently dropped or included in a KPI.
"""

import csv
import os
import random
import sqlite3

REGIONS = ["West", "Central", "East", "South"]
PRODUCT_LINES = ["Implants", "Instruments", "Imaging", "Services"]
MONTHS = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]

DAX_CATALOGUE = [
    ("Total Revenue", "SUM(fact_orders[revenue])"),
    ("Order Count", "COUNTROWS(fact_orders)"),
    ("Avg Order Value", "DIVIDE([Total Revenue], [Order Count])"),
    ("On-Time %", "DIVIDE(CALCULATE([Order Count], fact_orders[on_time]=TRUE), [Order Count])"),
    ("Revenue MoM %", "DIVIDE([Total Revenue]-CALCULATE([Total Revenue], DATEADD(dim_month[month],-1,MONTH)), CALCULATE([Total Revenue], DATEADD(dim_month[month],-1,MONTH)))"),
    ("Region Share %", "DIVIDE([Total Revenue], CALCULATE([Total Revenue], ALL(dim_region)))"),
]

# Databricks / Spark SQL view definitions for the same model. These are
# definitions only; they are not executed against a live workspace.
DATABRICKS_VIEWS = {
    "vw_ops_revenue_by_region_month": (
        "CREATE OR REPLACE VIEW vw_ops_revenue_by_region_month AS "
        "SELECT region, month, COUNT(*) AS order_count, "
        "SUM(revenue) AS total_revenue, AVG(revenue) AS avg_order_value, "
        "AVG(CASE WHEN on_time THEN 1.0 ELSE 0.0 END) AS on_time_rate "
        "FROM fact_orders GROUP BY region, month"
    ),
    "vw_ops_revenue_by_product_line": (
        "CREATE OR REPLACE VIEW vw_ops_revenue_by_product_line AS "
        "SELECT product_line, COUNT(*) AS order_count, "
        "SUM(revenue) AS total_revenue "
        "FROM fact_orders GROUP BY product_line"
    ),
}


def seed_orders(seed=42, n=480):
    """Deterministic synthetic operations orders plus 4 planted defects."""
    rng = random.Random(seed)
    orders = []
    for i in range(n):
        orders.append({
            "order_id": f"ORD-{i + 1:04d}",
            "month": rng.choice(MONTHS),
            "region": rng.choice(REGIONS),
            "product_line": rng.choice(PRODUCT_LINES),
            "revenue": round(rng.uniform(500, 25000), 2),
            "on_time": rng.random() < 0.88,
        })
    orders.append({"order_id": "ORD-0001", "month": "2026-07", "region": "West",
                   "product_line": "Implants", "revenue": 1000.0, "on_time": True})
    orders.append({"order_id": "ORD-BAD1", "month": "2026-07", "region": "West",
                   "product_line": "Implants", "revenue": -50.0, "on_time": True})
    orders.append({"order_id": "ORD-BAD2", "month": "2026-07", "region": "Nowhere",
                   "product_line": "Implants", "revenue": 1000.0, "on_time": True})
    orders.append({"order_id": "ORD-BAD3", "month": "2026-13", "region": "East",
                   "product_line": "Imaging", "revenue": 1000.0, "on_time": False})
    return orders


def validate_orders(orders):
    """Split into (valid, quarantined[(row, reason)])."""
    valid, quarantined, seen = [], [], set()
    for row in orders:
        if row["order_id"] in seen:
            quarantined.append((row, "duplicate order_id")); continue
        seen.add(row["order_id"])
        if row["revenue"] is None or row["revenue"] < 0:
            quarantined.append((row, "negative or missing revenue")); continue
        if row["region"] not in REGIONS:
            quarantined.append((row, "unknown region")); continue
        if row["month"] not in MONTHS:
            quarantined.append((row, "invalid month")); continue
        if row["product_line"] not in PRODUCT_LINES:
            quarantined.append((row, "unknown product_line")); continue
        valid.append(row)
    return valid, quarantined


def kpis(valid):
    """KPIs in Python, reconciled against independent SQL aggregates."""
    total_revenue = round(sum(r["revenue"] for r in valid), 2)
    by_region, by_month = {}, {}
    for r in valid:
        for bucket, key in ((by_region, r["region"]), (by_month, r["month"])):
            b = bucket.setdefault(key, {"orders": 0, "revenue": 0.0, "on_time": 0})
            b["orders"] += 1; b["revenue"] += r["revenue"]
            b["on_time"] += 1 if r["on_time"] else 0
    for bucket in (by_region, by_month):
        for b in bucket.values():
            b["revenue"] = round(b["revenue"], 2)
            b["avg_order_value"] = round(b["revenue"] / b["orders"], 2)
            b["on_time_pct"] = round(100.0 * b["on_time"] / b["orders"], 2)
            b["share_pct"] = round(100.0 * b["revenue"] / total_revenue, 2) if total_revenue else 0.0
    months_sorted = sorted(by_month)
    for prev, cur in zip(months_sorted, months_sorted[1:]):
        p = by_month[prev]["revenue"]
        by_month[cur]["mom_pct"] = round(100.0 * (by_month[cur]["revenue"] - p) / p, 2) if p else None
    if months_sorted:
        by_month[months_sorted[0]]["mom_pct"] = None

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE fact_orders (order_id TEXT, month TEXT, region TEXT,"
                 " product_line TEXT, revenue REAL, on_time INTEGER)")
    conn.executemany("INSERT INTO fact_orders VALUES (?,?,?,?,?,?)",
                     [(r["order_id"], r["month"], r["region"], r["product_line"],
                       r["revenue"], 1 if r["on_time"] else 0) for r in valid])
    sql_total = conn.execute("SELECT ROUND(SUM(revenue),2) FROM fact_orders").fetchone()[0]
    sql_regions = dict(conn.execute(
        "SELECT region, ROUND(SUM(revenue),2) FROM fact_orders GROUP BY region").fetchall())
    conn.close()
    mismatches = 0 if abs(sql_total - total_revenue) <= 0.01 else 1
    mismatches += sum(1 for k, v in sql_regions.items()
                      if abs(v - by_region[k]["revenue"]) > 0.01)
    return {"total_revenue": total_revenue, "order_count": len(valid),
            "by_region": by_region, "by_month": by_month,
            "sql_mismatches": mismatches}


def tableau_workbook_spec():
    """Tableau-style workbook spec; validated against known fields."""
    return {
        "workbook": "Operations KPI Dashboard",
        "data_source": "vw_ops_revenue_by_region_month",
        "calculated_fields": [name for name, _ in DAX_CATALOGUE],
        "sheets": [
            {"name": "Revenue by Region", "measures": ["Total Revenue", "Region Share %"],
             "dimensions": ["region"]},
            {"name": "Monthly Trend", "measures": ["Total Revenue", "Revenue MoM %"],
             "dimensions": ["month"]},
            {"name": "Delivery Quality", "measures": ["On-Time %", "Avg Order Value"],
             "dimensions": ["region", "product_line"]},
        ],
        "dashboards": [{"name": "Ops Overview",
                        "sheets": ["Revenue by Region", "Monthly Trend", "Delivery Quality"]}],
    }


def validate_workbook(spec):
    errors, known = [], {name for name, _ in DAX_CATALOGUE}
    sheet_names = {s["name"] for s in spec["sheets"]}
    for sheet in spec["sheets"]:
        if not sheet["measures"]:
            errors.append(f"{sheet['name']}: no measures")
        for m in sheet["measures"]:
            if m not in known:
                errors.append(f"{sheet['name']}: unknown measure {m}")
    for dash in spec["dashboards"]:
        for s in dash["sheets"]:
            if s not in sheet_names:
                errors.append(f"{dash['name']}: missing sheet {s}")
    return errors


def export_excel_csvs(result, quarantined, out_dir):
    """Excel-ready CSVs a stakeholder can open without a BI licence."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    def dump(name, fields, rows):
        path = os.path.join(out_dir, name)
        with open(path, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(rows)
        written.append(name)
    dump("ops_kpi_by_region.csv",
         ["region", "orders", "revenue", "avg_order_value", "on_time_pct", "share_pct"],
         [{"region": k, **{f: v[f] for f in
           ("orders", "revenue", "avg_order_value", "on_time_pct", "share_pct")}}
          for k, v in sorted(result["by_region"].items())])
    dump("ops_kpi_by_month.csv",
         ["month", "orders", "revenue", "avg_order_value", "on_time_pct", "mom_pct"],
         [{"month": k, **{f: v[f] for f in
           ("orders", "revenue", "avg_order_value", "on_time_pct", "mom_pct")}}
          for k, v in sorted(result["by_month"].items())])
    dump("ops_dax_catalogue.csv", ["measure", "dax_definition"],
         [{"measure": n, "dax_definition": d} for n, d in DAX_CATALOGUE])
    dump("ops_exceptions.csv", ["order_id", "reason"],
         [{"order_id": r["order_id"], "reason": why} for r, why in quarantined])
    return written


def run(out_dir="dashboards"):
    orders = seed_orders()
    valid, quarantined = validate_orders(orders)
    result = kpis(valid)
    errors = validate_workbook(tableau_workbook_spec())
    files = export_excel_csvs(result, quarantined, out_dir)
    return {"orders": len(orders), "valid": len(valid),
            "quarantined": len(quarantined), "result": result,
            "workbook_errors": errors, "files": files}
