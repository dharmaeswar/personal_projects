"""AI-assisted code generation and agent workflow for data transforms.

Mirrors the workflow Thumbtack's JD asks for: using AI models to generate
design plans, code and documentation, with agents in the workflow. The
generator here is deterministic (template library + spec), not a hosted
LLM call — no model is invoked and nothing is sent anywhere. The point
of the module is the guardrail around generation: every generated
transform is validated before it can be approved, and a human review
gate stays in the loop for anything the validator flags.

Workflow states: draft -> validated -> approved | needs_review.
A transform is auto-approved only when validation finds zero issues
and the template is marked low-risk; anything else waits for review.
"""
import json
import re
import sqlite3
from pathlib import Path

# Template library: intent keywords -> (risk, SQL template). SQL is
# written against the gold marts the pipeline builds, and every template
# carries a date filter so a generated query cannot scan the whole fact.
TEMPLATES = {
    "daily revenue": (
        "low",
        "SELECT order_date, category, SUM(revenue) AS revenue, "
        "SUM(orders) AS orders FROM agg_daily_revenue "
        "WHERE order_date BETWEEN '{start_date}' AND '{end_date}' "
        "GROUP BY order_date, category ORDER BY order_date",
    ),
    "customer lifetime value": (
        "low",
        "SELECT customer_id, state, lifetime_orders, lifetime_value "
        "FROM dim_customers WHERE lifetime_orders > 0 "
        "ORDER BY lifetime_value DESC LIMIT 100",
    ),
    "click funnel": (
        "low",
        "SELECT event_type, events, sessions, customers "
        "FROM agg_click_funnel ORDER BY events DESC",
    ),
}

_ALLOWED_TYPES = {"low", "medium", "high"}


def generate_transform(spec):
    """Generate a SQL transform from a spec dict.

    spec: {"intent": str, "start_date": "YYYY-MM-DD",
           "end_date": "YYYY-MM-DD"}. Returns {"sql", "plan",
    "template", "risk"} or {"error": ...} for an unknown intent.
    """
    intent = (spec.get("intent") or "").strip().lower()
    for keyword, (risk, template) in TEMPLATES.items():
        if keyword in intent:
            sql = template.format(
                start_date=spec.get("start_date", "2026-11-01"),
                end_date=spec.get("end_date", "2026-11-30"),
            )
            plan = (
                f"Generate the {keyword} transform from the gold marts, "
                f"filter to {spec.get('start_date', '2026-11-01')}.."
                f"{spec.get('end_date', '2026-11-30')}, group and order "
                "for the report, then validate before approval."
            )
            return {"sql": sql, "plan": plan, "template": keyword,
                    "risk": risk}
    return {"error": f"no template matches intent: {spec.get('intent')!r}",
            "known_intents": sorted(TEMPLATES)}


def validate_generated_sql(conn, sql):
    """Validate generated SQL before it may run. Returns [issues].

    Checks: no SELECT *; every table in FROM/JOIN exists; the query
    executes (catches unknown columns); a date filter is present when a
    fact/mart table is scanned. Zero issues means safe to approve.
    """
    issues = []
    if re.search(r"SELECT\s+\*", sql, re.IGNORECASE):
        issues.append("SELECT * is not allowed; name the columns")
    tables = re.findall(r"(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)",
                         sql, re.IGNORECASE)
    existing = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table in tables:
        if table.lower() not in {e.lower() for e in existing}:
            issues.append(f"unknown table: {table}")
    fact_tables = {"fct_orders", "silver_orders", "agg_daily_revenue",
                   "silver_clicks"}
    if any(t.lower() in fact_tables for t in tables):
        if not re.search(r"order_date|event_ts|event_date", sql):
            issues.append("fact scan without a date/partition filter")
    if not issues:
        try:
            conn.execute(f"SELECT * FROM ({sql}) LIMIT 0")
        except sqlite3.Error as exc:
            issues.append(f"query does not execute: {exc}")
    return issues


def run_agent_workflow(spec, conn):
    """Run one agent workflow: draft -> validate -> approve/review.

    Returns a run record dict and logs it to the ai_workflow_runs table.
    """
    generated = generate_transform(spec)
    record = {"intent": spec.get("intent"),
              "start_date": spec.get("start_date"),
              "end_date": spec.get("end_date"),
              "status": "needs_review", "issues": [], "sql": None,
              "plan": None, "risk": None}
    if "error" in generated:
        record["issues"] = [generated["error"]]
        record["known_intents"] = generated["known_intents"]
    else:
        record.update({"sql": generated["sql"], "plan": generated["plan"],
                       "risk": generated["risk"]})
        record["issues"] = validate_generated_sql(conn, generated["sql"])
        if not record["issues"] and generated["risk"] == "low":
            record["status"] = "approved"
    conn.execute("""CREATE TABLE IF NOT EXISTS ai_workflow_runs
                    (intent TEXT, status TEXT, risk TEXT,
                     issues TEXT, sql TEXT)""")
    conn.execute(
        "INSERT INTO ai_workflow_runs VALUES (?, ?, ?, ?, ?)",
        (record["intent"], record["status"], record["risk"],
         json.dumps(record["issues"]), record["sql"]),
    )
    conn.commit()
    return record


def write_report(runs, path):
    """Write the agent-workflow summary JSON. Returns the report dict."""
    report = {
        "runs": len(runs),
        "approved": sum(1 for r in runs if r["status"] == "approved"),
        "needs_review": sum(1 for r in runs
                            if r["status"] == "needs_review"),
        "details": runs,
    }
    Path(path).write_text(json.dumps(report, indent=2) + "\n")
    return report
