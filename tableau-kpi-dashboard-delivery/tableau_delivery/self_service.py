"""Self-service report exports: CSVs, an HTML dashboard, a summary.

Business users get the same governed numbers without asking an
analyst to re-run anything: Excel-ready CSVs, a plain HTML dashboard
that lists the KPI tables, and a one-page stakeholder summary written
in plain language with findings and recommendations.
"""

import csv
import os


def export_csvs(rows_by_name, out_dir):
    """Write one CSV per KPI table; return the written paths."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name, rows in rows_by_name.items():
        path = os.path.join(out_dir, f"{name}.csv")
        if not rows:
            continue
        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        written.append(path)
    return written


def render_dashboard_html(tables, out_path):
    """Write a plain HTML dashboard with one table per KPI set."""
    parts = ["<html><head><title>Health Plan Product KPIs</title></head><body>",
             "<h1>Health Plan Product KPIs — self-service dashboard</h1>",
             "<p>All figures exclude quarantined rows. Source: claims mart.</p>"]
    for title, rows in tables.items():
        parts.append(f"<h2>{title}</h2>")
        if not rows:
            parts.append("<p>No data.</p>")
            continue
        cols = list(rows[0].keys())
        parts.append("<table border='1'><tr>" + "".join(
            f"<th>{c}</th>" for c in cols) + "</tr>")
        for r in rows:
            parts.append("<tr>" + "".join(
                f"<td>{r[c]}</td>" for c in cols) + "</tr>")
        parts.append("</table>")
    parts.append("</body></html>")
    with open(out_path, "w") as f:
        f.write("\n".join(parts))
    return out_path


def stakeholder_summary(by_product, by_channel, trend, variance, out_path):
    """Plain-language findings + recommendations; return the text."""
    top = by_product[0] if by_product else {}
    worst_var = variance[0] if variance else {}
    lines = [
        "Health Plan Product KPIs — stakeholder summary",
        "",
        f"Top product line by paid claims: {top.get('product_line')} "
        f"at ${top.get('paid', 0):,.2f} paid, average PMPM "
        f"${top.get('avg_pmpm', 0):,.2f}, denial rate "
        f"{top.get('denial_rate', 0):.2%}.",
        f"Highest cost vs target: {worst_var.get('product_line')} runs "
        f"{worst_var.get('variance_pct', 0)}% above its target PMPM of "
        f"${worst_var.get('target_pmpm', 0):,.2f}.",
        f"PMPM trend: {trend[0]['month']} ${trend[0]['pmpm']:,.2f} to "
        f"{trend[-1]['month']} ${trend[-1]['pmpm']:,.2f} "
        f"({trend[-1].get('mom_pct')}% month over month).",
        "",
        "Recommendations:",
        "1. Review the product line running furthest above its PMPM target "
        "before the next dashboard refresh.",
        "2. Share the denial-rate-by-channel sheet with the operations team "
        "and confirm the highest-denial channel first.",
        "3. Keep the extract refresh daily so the self-service dashboard "
        "never shows stale KPIs.",
        "",
        "Caveat: quarantined rows (negative paid amounts, unknown members, "
        "duplicate claim ids) are excluded from every figure above.",
    ]
    text = "\n".join(lines)
    with open(out_path, "w") as f:
        f.write(text + "\n")
    return text
