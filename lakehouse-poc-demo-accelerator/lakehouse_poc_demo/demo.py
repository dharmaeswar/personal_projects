"""Scripted live-demo runner for a Solutions Engineer.

Runs the full POC end to end and prints a timed demo script with
talking points and the Databricks differentiation to call out at each
step — the way an SE would run it live in front of a customer.
"""
from pathlib import Path

from . import generate, governance, model
from .pipeline import bronze_ingest, gold_aggregates, run_streaming, silver_clean

STEPS = [
    ("0:00", "Hook — one platform, not three",
     "Customer runs a warehouse, a streaming stack and an ML platform. "
     "Show one lakehouse doing all three on the same data."),
    ("2:00", "Bronze — raw ingest, nothing hidden",
     "Land raw orders and clickstream exactly as they arrive, defects "
     "included. Delta log shows every write; time travel can replay it."),
    ("6:00", "Silver — quality live, not in a slide",
     "Dedupe, schema enforcement and quarantine run in the pipeline. "
     "Bad rows are visible in quarantine, never silently dropped."),
    ("10:00", "Streaming — micro-batch clickstream",
     "Click events stream in; a 2-day watermark drops late arrivals "
     "from the live aggregate while bronze keeps them for replay."),
    ("13:00", "Gold — SQL-ready aggregates",
     "Daily revenue and customer lifetime value, built only from "
     "silver. This is the Databricks SQL mart the business queries."),
    ("16:00", "ML — churn model with MLflow tracking",
     "Train on gold features, log params and metrics, compare two runs. "
     "Same platform, same governance, no data movement."),
    ("19:00", "Governance — Unity Catalog",
     "Email is masked for analysts, visible for admins. Lineage shows "
     "bronze to gold to model in one view."),
    ("21:00", "Close — reusable asset",
     "This whole kit is a solution accelerator: the customer takes the "
     "notebooks, the pipeline and the governance setup as a starting point."),
]


def run_demo(out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = generate.generate()
    defects = generate.defect_summary(data)
    bronze = bronze_ingest(data, out_dir)
    silver = silver_clean(out_dir, set(data["customers"]["customer_id"]))
    streaming = run_streaming(out_dir, data["clicks"])
    gold = gold_aggregates(out_dir)
    run_a = model.train_run(out_dir, "churn-logreg-C1.0", c_value=1.0)
    run_b = model.train_run(out_dir, "churn-logreg-C0.1", c_value=0.1)
    cat = governance.build_demo_catalog()
    cat.save(out_dir)
    return {
        "defects": defects, "bronze": bronze, "silver": silver,
        "streaming": streaming, "gold": gold,
        "runs": [run_a, run_b],
        "tables_registered": len(cat.tables),
        "lineage_edges": len(cat.lineage),
    }


def print_script(result: dict) -> str:
    """Render the timed demo script as text (also written to demo_report.md)."""
    lines = ["LAKEHOUSE POC — LIVE DEMO SCRIPT (22 minutes)", ""]
    for time, title, talk in STEPS:
        lines.append(f"[{time}] {title}")
        lines.append(f"       {talk}")
    lines.append("")
    lines.append("DEMO RESULTS")
    lines.append(f"  Bronze: {result['bronze']['bronze_orders']} orders, "
                 f"{result['bronze']['bronze_clicks']} click events landed raw")
    lines.append(f"  Defects planted: {result['defects']['duplicate_order_ids']} duplicate orders, "
                 f"{result['defects']['negative_amounts']} negative amounts, "
                 f"{result['defects']['unknown_customers']} unknown customers")
    lines.append(f"  Silver: {result['silver']['silver_rows']} clean rows, "
                 f"{result['silver']['quarantined']} quarantined, "
                 f"{result['silver']['duplicates_removed']} duplicates removed")
    lines.append(f"  Streaming: {result['streaming']['events_processed']} events in "
                 f"{result['streaming']['batches']} micro-batches, "
                 f"{result['streaming']['late_events_dropped']} late events dropped")
    lines.append(f"  Gold: total revenue ${result['gold']['total_revenue']:,.2f} across "
                 f"{result['gold']['gold_daily_rows']} daily rows")
    for run in result["runs"]:
        lines.append(f"  ML {run['run_name']}: accuracy {run['metrics']['accuracy']}, "
                     f"ROC AUC {run['metrics']['roc_auc']}")
    lines.append(f"  Governance: {result['tables_registered']} tables registered, "
                 f"{result['lineage_edges']} lineage edges")
    return "\n".join(lines) + "\n"
