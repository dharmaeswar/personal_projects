"""End-to-end runner: generate -> bronze -> dedupe/quarantine -> stream
-> silver -> gold -> Dataform models -> validation -> metadata/cost.

Usage: python run_pipeline.py [work_dir]
Writes warehouse.db and output/*.json + output/pipeline_report.md.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from retail_platform import ai_workflow, api, cost, dag, dataform_runner
from retail_platform import feature_store, generate, ingest
from retail_platform import metadata, sdlc_framework, transforms, validation

WORK = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("work")
DATA = WORK / "data"
OUT = WORK / "output"
DB = WORK / "warehouse.db"


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    state = {}

    def ingest_bronze():
        state["generated"] = generate.generate(DATA)
        conn = ingest.connect(DB)
        try:
            state["bronze"] = ingest.load_bronze(conn, DATA)
        finally:
            conn.close()
        return state["bronze"]

    def dedupe_and_quarantine():
        conn = ingest.connect(DB)
        try:
            kept_o, dup_o = ingest.dedupe_orders(conn)
            kept_c, dup_c = ingest.dedupe_clicks(conn)
            q_o = ingest.quarantine_orders(conn)
            q_c = ingest.quarantine_clicks(conn)
        finally:
            conn.close()
        state["dedupe"] = {"orders_kept": kept_o, "orders_dupes": dup_o,
                           "clicks_kept": kept_c, "clicks_dupes": dup_c}
        state["quarantine"] = {"orders": q_o, "clicks": q_c}
        return state["dedupe"]

    def stream_clicks():
        conn = ingest.connect(DB)
        try:
            accepted, late = ingest.stream_clicks(conn)
        finally:
            conn.close()
        state["stream"] = {"accepted": accepted, "late": late}
        return state["stream"]

    def build_silver():
        conn = ingest.connect(DB)
        try:
            n_orders = transforms.build_silver_orders(conn)
            n_clicks = transforms.build_silver_clicks(conn)
        finally:
            conn.close()
        state["silver"] = {"orders": n_orders, "clicks": n_clicks}
        return state["silver"]

    def build_gold():
        conn = ingest.connect(DB)
        try:
            counts = transforms.build_gold(conn)
            state["funnel"] = transforms.funnel_conversion(conn)
        finally:
            conn.close()
        state["gold"] = counts
        return counts

    def dataform_models():
        conn = ingest.connect(DB)
        try:
            results = dataform_runner.run_all(
                conn, Path(__file__).parent / "retail_platform" / "dataform")
        finally:
            conn.close()
        state["dataform"] = results
        return results

    def validate():
        conn = ingest.connect(DB)
        try:
            report = validation.write_report(conn, OUT / "validation.json")
        finally:
            conn.close()
        state["validation"] = report
        return {"passed": report["passed"], "failed": report["failed"]}

    def metadata_and_cost():
        conn = ingest.connect(DB)
        try:
            registry = metadata.write_registry(conn, OUT / "registry.json")
            cost_report = cost.write_report(conn, OUT / "cost.json")
        finally:
            conn.close()
        state["registry_tables"] = len(registry["tables"])
        state["cost"] = cost_report
        return {"tables": len(registry["tables"])}

    def feature_store_build():
        conn = ingest.connect(DB)
        try:
            report = feature_store.write_report(
                conn, "2026-11-15", OUT / "feature_store.json")
        finally:
            conn.close()
        state["feature_store"] = report
        return {"customer_features": report["customer_features"],
                "product_features": report["product_features"],
                "leaked": report["leakage"]["leaked"],
                "mismatches": report["consistency"]["mismatches"]}

    def ai_workflow_run():
        conn = ingest.connect(DB)
        try:
            runs = [ai_workflow.run_agent_workflow(
                {"intent": "daily revenue by category",
                 "start_date": "2026-11-01", "end_date": "2026-11-15"}, conn),
                ai_workflow.run_agent_workflow(
                {"intent": "customer lifetime value"}, conn)]
            report = ai_workflow.write_report(runs, OUT / "ai_workflow.json")
        finally:
            conn.close()
        state["ai_workflow"] = report
        return {"runs": report["runs"], "approved": report["approved"],
                "needs_review": report["needs_review"]}

    def sdlc_review():
        reviews = [sdlc_framework.review_new_event({
            "name": "return_initiated",
            "fields": {"event_id": "string", "event_ts": "timestamp",
                       "order_id": "string", "reason": "string",
                       "customer_email": "string"},
            "owner": "embedded-data-eng",
            "retention_days": 365,
            "pii_fields": ["customer_email"],
            "pii_handling": {"customer_email": "hash before warehouse load"},
            "description": "Customer starts a return for an order.",
        })]
        report = sdlc_framework.write_report(reviews, OUT / "sdlc_review.json")
        state["sdlc"] = report
        return {"reviews": report["reviews"],
                "approved": report["approved"],
                "blocked": report["blocked"]}

    callables = {
        "ingest_bronze": ingest_bronze,
        "dedupe_and_quarantine": dedupe_and_quarantine,
        "stream_clicks": stream_clicks,
        "build_silver": build_silver,
        "build_gold": build_gold,
        "dataform_models": dataform_models,
        "validate": validate,
        "metadata_and_cost": metadata_and_cost,
        "feature_store": feature_store_build,
        "ai_workflow": ai_workflow_run,
        "sdlc_review": sdlc_review,
    }
    results = dag.run_dag(dag.TASKS, callables)
    failed = [k for k, v in results.items() if v["status"] == "failed"]
    if failed:
        raise SystemExit(f"DAG failed at: {failed}: {results[failed[0]]}")

    total_revenue = 0.0
    conn = ingest.connect(DB)
    try:
        total_revenue = conn.execute(
            "SELECT COALESCE(SUM(revenue), 0) FROM agg_daily_revenue"
        ).fetchone()[0]
    finally:
        conn.close()

    lines = [
        "# Online Retail BigQuery Data Platform — pipeline report",
        "",
        f"- Source rows generated: {state['generated']}",
        f"- Bronze rows loaded: {state['bronze']}",
        f"- Dedupe: {state['dedupe']}",
        f"- Quarantine: {state['quarantine']}",
        f"- Streaming clicks: {state['stream']} (2-hour watermark)",
        f"- Silver rows: {state['silver']}",
        f"- Gold tables: {state['gold']}",
        f"- Click-to-purchase funnel: {state['funnel']}",
        f"- Total gold revenue: ${total_revenue:,.2f}",
        f"- Validation: {state['validation']['passed']} passed, "
        f"{state['validation']['failed']} failed",
        f"- Dataform models: {[(m['table'], m['rows']) for m in state['dataform']]}",
        f"- Metadata registry tables: {state['registry_tables']}",
        f"- Feature store (as of 2026-11-15): "
        f"{state['feature_store']['customer_features']} customer features, "
        f"{state['feature_store']['product_features']} product features, "
        f"leakage: {state['feature_store']['leakage']['leaked']}, "
        f"train/serve mismatches: "
        f"{state['feature_store']['consistency']['mismatches']}",
        f"- AI workflow runs: {state['ai_workflow']['runs']} "
        f"({state['ai_workflow']['approved']} approved, "
        f"{state['ai_workflow']['needs_review']} needs review)",
        f"- SDLC event reviews: {state['sdlc']['reviews']} "
        f"({state['sdlc']['approved']} approved, "
        f"{state['sdlc']['blocked']} blocked)",
        f"- Storage: {state['cost']['total_gb']} GB, "
        f"${state['cost']['storage_cost_usd_per_month']}/month (model)",
        f"- Daily report scan saving, partitioned + clustered: "
        f"{state['cost']['query_model']['clustered_saving_pct']}%",
        "",
        "## Cost recommendations",
        "",
    ] + [f"- {r}" for r in state["cost"]["recommendations"]]
    (OUT / "pipeline_report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return results


if __name__ == "__main__":
    main()
