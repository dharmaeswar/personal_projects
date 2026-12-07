"""Emerging biopharma commercial analytics (added Dec 7, 2026 for an
IQVIA Emerging BioPharma Analytics role).

Turns synthetic syndicated-style sales data for oncology and specialty
products into the commercial analytics a biopharma consulting team
delivers: market share by product and therapy area, period-over-period
growth, prescriber (HCP) targeting by decile, and a stakeholder summary
— with the same validation, quarantine and Python/SQL reconciliation
as the rest of the suite.

All data is synthetic and seeded (random.Random(7)). Product names,
HCP ids and sales figures are invented for this demo; nothing here uses
real IQVIA syndicated data, real drug names, or any real company's
figures, and nothing claims affiliation with IQVIA or any drug maker.
The CSV exports open directly in Excel; this module does not open or
drive Power BI or any BI product.

Planted faults (the validation layer must catch all of them):
  * SAL-999901: negative sales amount.
  * SAL-999902: sales amount missing (None).
  * SAL-999903: duplicate of the first sale's sale_id.
  * SAL-999904: sale for product PRD-99, which does not exist.
"""

import csv
import os
import random
from collections import defaultdict

MONTHS = ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]
FIRST_HALF = MONTHS[:3]
SECOND_HALF = MONTHS[3:]
REGIONS = ["Northeast", "Southeast", "Midwest", "West"]

# Synthetic products: code, display name, therapy area, unit price ($).
PRODUCTS = [
    {"product_id": "PRD-01", "name": "ONC-A (NSCLC)", "therapy_area": "Oncology",
     "unit_price": 8200.0},
    {"product_id": "PRD-02", "name": "ONC-B (breast)", "therapy_area": "Oncology",
     "unit_price": 6400.0},
    {"product_id": "PRD-03", "name": "ONC-C (myeloma)", "therapy_area": "Oncology",
     "unit_price": 9500.0},
    {"product_id": "PRD-04", "name": "SPC-A (rare disease)", "therapy_area": "Specialty",
     "unit_price": 4800.0},
    {"product_id": "PRD-05", "name": "SPC-B (immunology)", "therapy_area": "Specialty",
     "unit_price": 3900.0},
    {"product_id": "PRD-06", "name": "SPC-C (neurology)", "therapy_area": "Specialty",
     "unit_price": 5100.0},
]

SPECIALTIES = ["Oncology", "Hematology", "Immunology", "Neurology", "Rare Disease"]

CHECKS = ["negative_sales", "missing_sales", "duplicate_sale_id", "unknown_product"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS biopharma_products (
    product_id TEXT PRIMARY KEY, name TEXT, therapy_area TEXT,
    unit_price REAL);
CREATE TABLE IF NOT EXISTS biopharma_hcps (
    hcp_id TEXT PRIMARY KEY, specialty TEXT, region TEXT, decile INTEGER);
CREATE TABLE IF NOT EXISTS biopharma_sales (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT, sale_id TEXT, product_id TEXT,
    hcp_id TEXT, region TEXT, month TEXT, units INTEGER, sales REAL);
"""


def generate(seed=7):
    """Seeded synthetic products, HCPs and monthly sales rows."""
    rng = random.Random(seed)
    hcps = []
    deciles = [d for d in range(1, 11) for _ in range(12)]
    rng.shuffle(deciles)
    for i in range(1, 121):
        hcps.append({
            "hcp_id": f"HCP-{i:04d}",
            "specialty": SPECIALTIES[(i - 1) % len(SPECIALTIES)],
            "region": REGIONS[(i - 1) % len(REGIONS)],
            "decile": deciles[i - 1],
        })
    sales = []
    n = 1
    for product in PRODUCTS:
        for month in MONTHS:
            chosen = rng.sample(hcps, 40)
            for hcp in chosen:
                units = rng.randint(1, 40)
                sales.append({
                    "sale_id": f"SAL-{n:06d}",
                    "product_id": product["product_id"],
                    "hcp_id": hcp["hcp_id"],
                    "region": hcp["region"],
                    "month": month,
                    "units": units,
                    "sales": round(units * product["unit_price"], 2),
                })
                n += 1
    # Planted faults.
    first = sales[0]
    sales.append({"sale_id": "SAL-999901", "product_id": "PRD-01",
                  "hcp_id": "HCP-0001", "region": "Northeast",
                  "month": "2026-05", "units": 5, "sales": -41000.0})
    sales.append({"sale_id": "SAL-999902", "product_id": "PRD-02",
                  "hcp_id": "HCP-0002", "region": "Southeast",
                  "month": "2026-06", "units": 3, "sales": None})
    sales.append({"sale_id": first["sale_id"], "product_id": first["product_id"],
                  "hcp_id": first["hcp_id"], "region": first["region"],
                  "month": first["month"], "units": 9,
                  "sales": round(9 * PRODUCTS[0]["unit_price"], 2)})
    sales.append({"sale_id": "SAL-999904", "product_id": "PRD-99",
                  "hcp_id": "HCP-0003", "region": "Midwest",
                  "month": "2026-07", "units": 2, "sales": 12800.0})
    return {"products": PRODUCTS, "hcps": hcps, "sales": sales}


def load(conn, dataset):
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO biopharma_products VALUES (:product_id, :name,"
        " :therapy_area, :unit_price)",
        dataset["products"])
    conn.executemany(
        "INSERT INTO biopharma_hcps VALUES (:hcp_id, :specialty, :region, :decile)",
        dataset["hcps"])
    conn.executemany(
        "INSERT INTO biopharma_sales (sale_id, product_id, hcp_id, region,"
        " month, units, sales)"
        " VALUES (:sale_id, :product_id, :hcp_id, :region, :month, :units, :sales)",
        dataset["sales"])
    conn.commit()


def validate_sales(conn):
    """Return (valid_rows, exceptions) for the biopharma sales table."""
    rows = conn.execute("SELECT * FROM biopharma_sales ORDER BY row_id").fetchall()
    product_ids = {r["product_id"] for r in
                   conn.execute("SELECT product_id FROM biopharma_products")}
    seen_sale = set()
    valid, exceptions = [], []
    for row in rows:
        d = dict(row)
        problems = []
        if d["sales"] is None:
            problems.append("missing_sales")
        elif d["sales"] < 0:
            problems.append("negative_sales")
        if d["sale_id"] in seen_sale:
            problems.append("duplicate_sale_id")
        seen_sale.add(d["sale_id"])
        if d["product_id"] not in product_ids:
            problems.append("unknown_product")
        if problems:
            for p in problems:
                exceptions.append({"sale_id": d["sale_id"], "check": p,
                                   "detail": f"sales={d['sales']} product={d['product_id']}"})
        else:
            valid.append(d)
    return valid, exceptions


def reconcile_python_vs_sql(conn, valid):
    """Compare Python aggregates with SQL GROUP BY aggregates.

    Returns a list of mismatches (empty when the two agree within 0.01).
    """
    py_totals = {}
    for d in valid:
        key = (d["month"], d["product_id"])
        py_totals[key] = py_totals.get(key, 0.0) + d["sales"]
    sql_rows = conn.execute(
        "SELECT month, product_id, SUM(sales) AS total FROM biopharma_sales s"
        " WHERE sales IS NOT NULL AND sales >= 0"
        " AND s.row_id = (SELECT MIN(row_id) FROM biopharma_sales s2"
        "                WHERE s2.sale_id = s.sale_id)"
        " AND s.product_id IN (SELECT product_id FROM biopharma_products)"
        " GROUP BY month, product_id").fetchall()
    sql_totals = {(r["month"], r["product_id"]): r["total"] for r in sql_rows}
    mismatches = []
    for key, py_total in py_totals.items():
        sql_total = sql_totals.get(key)
        if sql_total is None or abs(py_total - sql_total) > 0.01:
            mismatches.append({"month": key[0], "product_id": key[1],
                               "python_total": round(py_total, 2),
                               "sql_total": None if sql_total is None else round(sql_total, 2)})
    for key in sql_totals:
        if key not in py_totals:
            mismatches.append({"month": key[0], "product_id": key[1],
                               "python_total": 0.0, "sql_total": round(sql_totals[key], 2)})
    return mismatches


def market_share(valid, products):
    """Per product: total sales, share within its therapy area, overall share."""
    totals = defaultdict(float)
    for d in valid:
        totals[d["product_id"]] += d["sales"]
    area_totals = defaultdict(float)
    for p in products:
        area_totals[p["therapy_area"]] += totals[p["product_id"]]
    overall = sum(totals.values())
    out = []
    for p in products:
        total = round(totals[p["product_id"]], 2)
        out.append({
            "product_id": p["product_id"],
            "name": p["name"],
            "therapy_area": p["therapy_area"],
            "total_sales": total,
            "area_share_pct": round(total / area_totals[p["therapy_area"]] * 100, 2),
            "overall_share_pct": round(total / overall * 100, 2),
        })
    return sorted(out, key=lambda r: r["total_sales"], reverse=True)


def growth_by_product(valid):
    """First-half (May–Jul) vs second-half (Aug–Oct) sales per product."""
    first = defaultdict(float)
    second = defaultdict(float)
    for d in valid:
        if d["month"] in FIRST_HALF:
            first[d["product_id"]] += d["sales"]
        else:
            second[d["product_id"]] += d["sales"]
    out = []
    for pid in sorted(set(first) | set(second)):
        f, s = round(first[pid], 2), round(second[pid], 2)
        out.append({
            "product_id": pid,
            "first_half_sales": f,
            "second_half_sales": s,
            "growth_pct": (None if f == 0 else round((s - f) / f * 100, 2)),
        })
    return out


def prescriber_targets(valid, hcps, limit=10):
    """Top HCPs by valid sales, with their decile; plus decile 9–10 share."""
    totals = defaultdict(float)
    counts = defaultdict(int)
    for d in valid:
        totals[d["hcp_id"]] += d["sales"]
        counts[d["hcp_id"]] += 1
    info = {h["hcp_id"]: h for h in hcps}
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    top = [{"hcp_id": hid, "specialty": info[hid]["specialty"],
            "region": info[hid]["region"], "decile": info[hid]["decile"],
            "sales": round(total, 2), "sale_rows": counts[hid]}
           for hid, total in ranked]
    overall = sum(totals.values())
    top_decile_sales = sum(t for hid, t in totals.items()
                           if info[hid]["decile"] >= 9)
    return top, {
        "top_decile_share_pct": round(top_decile_sales / overall * 100, 2),
        "top_decile_hcp_count": sum(1 for h in hcps if h["decile"] >= 9),
    }


def _write_csv(path, fieldnames, rows):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def export_biopharma(out_dir, shares, growth, targets, exceptions):
    """Write Excel-ready CSVs for the biopharma analytics. Returns file names."""
    os.makedirs(out_dir, exist_ok=True)
    _write_csv(os.path.join(out_dir, "biopharma_market_share.csv"),
               ["product_id", "name", "therapy_area", "total_sales",
                "area_share_pct", "overall_share_pct"], shares)
    _write_csv(os.path.join(out_dir, "biopharma_growth.csv"),
               ["product_id", "first_half_sales", "second_half_sales", "growth_pct"],
               growth)
    _write_csv(os.path.join(out_dir, "biopharma_prescriber_targets.csv"),
               ["hcp_id", "specialty", "region", "decile", "sales", "sale_rows"],
               targets)
    _write_csv(os.path.join(out_dir, "biopharma_exceptions.csv"),
               ["sale_id", "check", "detail"], exceptions)
    return ["biopharma_market_share.csv", "biopharma_growth.csv",
            "biopharma_prescriber_targets.csv", "biopharma_exceptions.csv"]


def summary_section(shares, growth, targets, decile_summary,
                    n_valid, n_total, exceptions, mismatches):
    """Stakeholder-summary text for the biopharma analytics."""
    total_sales = sum(r["total_sales"] for r in shares)
    lines = [
        "",
        "EMERGING BIOPHARMA ANALYTICS (synthetic syndicated-style data, May–Oct 2026)",
        "-" * 74,
        f"Sales rows processed: {n_total} ({n_valid} valid, "
        f"{len(exceptions)} exceptions queued for review).",
        f"Total valid sales: ${total_sales:,.2f} across "
        f"{len(shares)} products and 2 therapy areas.",
        "",
        "Market share by product (% of its therapy area):",
    ]
    for r in shares:
        lines.append(f"  {r['product_id']} {r['name']:<24} ${r['total_sales']:>14,.2f}  "
                     f"{r['area_share_pct']:>5.2f}% of {r['therapy_area']}")
    lines.append("")
    lines.append("Growth, second half vs first half (Aug–Oct vs May–Jul):")
    for g in growth:
        change = "n/a" if g["growth_pct"] is None else f"{g['growth_pct']:+.2f}%"
        lines.append(f"  {g['product_id']}: ${g['first_half_sales']:>12,.2f} -> "
                     f"${g['second_half_sales']:>12,.2f}  {change:>8}")
    lines.append("")
    lines.append("Top 3 prescribers by sales (targeting list):")
    for t in targets[:3]:
        lines.append(f"  {t['hcp_id']} ({t['specialty']}, {t['region']}, decile {t['decile']}): "
                     f"${t['sales']:,.2f} across {t['sale_rows']} sale rows")
    lines.append(f"Decile 9–10 prescribers ({decile_summary['top_decile_hcp_count']} HCPs) "
                 f"drive {decile_summary['top_decile_share_pct']:.2f}% of valid sales.")
    lines.append(f"Data quality: {len(exceptions)} exceptions queued; "
                 f"Python/SQL reconciliation mismatches: {len(mismatches)}.")
    lines.append("All figures exclude invalid rows; exceptions are listed in "
                 "dashboards/biopharma_exceptions.csv for review.")
    return "\n".join(lines) + "\n"
