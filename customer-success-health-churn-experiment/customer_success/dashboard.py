"""Self-contained HTML dashboard from computed results.

One file, no external assets, no JavaScript: every table in it is built
from the same computed results the pipeline and the models produced, so
the dashboard can never disagree with the analysis. It combines the
sources a Customer Analytics stakeholder asks for in one place — KPIs,
health mix, satisfaction by band, model performance, program performance,
and next-best-action counts.
"""
import html


def _table(title, columns, rows):
    cells = "".join(
        "<tr>" + "".join("<td>" + html.escape(str(v)) + "</td>" for v in row) + "</tr>"
        for row in rows
    )
    head = "".join(f"<th>{html.escape(c)}</th>" for c in columns)
    return (f"<h2>{html.escape(title)}</h2>"
            f"<table><tr>{head}</tr>{cells}</table>")


def build_dashboard(results, path):
    """Write the dashboard HTML to `path` and return the path."""
    kpis = results.get("kpis") or {}
    mix = results.get("health_mix") or {}
    retention = results.get("retention_by_band") or {}
    churn = results.get("churn") or {}
    expansion = results.get("expansion") or {}
    programs = results.get("program_performance") or []
    sat = results.get("satisfaction_by_band") or []
    actions = results.get("next_best_action_counts") or {}

    sections = ["<h1>Customer Success — Analytics Dashboard</h1>",
                "<p>All data is synthetic and seeded. Every number below "
                "comes from the same computed run; nothing is hand-typed.</p>"]

    if kpis:
        sections.append(_table("KPIs", ["Metric", "Value"], [
            ("Customers", kpis.get("n")),
            ("Retention rate", kpis.get("retention_rate")),
            ("Expansion rate", kpis.get("expansion_rate")),
            ("Adoption rate (>= 4 of 8 features)", kpis.get("adoption_rate")),
            ("Median time-to-value (days)", kpis.get("time_to_value_days")),
            ("Tickets per customer (90d)", kpis.get("tickets_per_customer")),
            ("Mean NPS", kpis.get("nps_mean")),
        ]))

    if mix:
        sections.append(_table("Health mix & retention", ["Band", "Customers", "Retention"], [
            (band, mix.get(band), retention.get(band))
            for band in ("Healthy", "Watch", "At-Risk")
        ]))

    if sat:
        sections.append(_table("Satisfaction by health band",
                               ["Band", "Customers", "Mean NPS", "Mean tickets (90d)"], [
            (r["health_band"], r["customers"], r["mean_nps"], r["mean_tickets_90d"])
            for r in sat
        ]))

    if churn or expansion:
        sections.append(_table("Propensity models (held-out)", ["Model", "AUC", "Log loss"], [
            ("Churn", churn.get("auc"), churn.get("log_loss")),
            ("Expansion", expansion.get("auc"), expansion.get("log_loss")),
        ]))

    if programs:
        sections.append(_table("Program performance", [
            "Program", "Treated n", "Control n", "Treated retention",
            "Control retention", "Retention lift (pp)",
            "Median time-to-value (treated)", "Mean usage lift"], [
            (r["program"], r["treated_n"], r["control_n"],
             r["treated_retention"], r["control_retention"],
             r["retention_lift_pp"],
             r["treated_median_time_to_value_days"], r["mean_usage_lift"])
            for r in programs
        ]))

    if actions:
        sections.append(_table("Next best actions", ["Action", "Customers"], [
            (action, count) for action, count in sorted(
                actions.items(), key=lambda kv: -kv[1])
        ]))

    page = ("<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<title>Customer Success — Analytics Dashboard</title>"
            "<style>body{font-family:sans-serif;max-width:900px;margin:2em auto}"
            "table{border-collapse:collapse;margin-bottom:1.5em}"
            "th,td{border:1px solid #999;padding:4px 10px;text-align:left}"
            "th{background:#eee}</style></head><body>"
            + "".join(sections) + "</body></html>")
    with open(path, "w") as f:
        f.write(page)
    return path
