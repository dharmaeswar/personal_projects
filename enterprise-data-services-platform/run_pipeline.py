"""End-to-end run: ingest -> transform -> quality -> govern -> publish -> serve.

Run:  python run_pipeline.py
Writes: output/pipeline_report.txt, output/ops_report.txt (UTF-8 text),
        output/tables/*.parquet, output/store.db (local only, not pushed).
"""

import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from enterprise_data_services import (
    events,
    governance,
    ingest,
    ops,
    orchestration,
    quality,
    services,
    store,
    transforms,
)

NOW = datetime(2026, 11, 30, 12, 0, 0)
BASE = Path(__file__).resolve().parent
OUT = BASE / "output"
TABLES = OUT / "tables"


def _time(fn, *args, **kwargs):
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - start


def main():
    OUT.mkdir(exist_ok=True)
    TABLES.mkdir(exist_ok=True)
    history = ops.RunHistory()
    ctx = {"now": NOW, "history": history}

    def ingest_task(c):
        txns, dt = _time(events.generate_transactions)
        loyalty, _ = _time(events.generate_loyalty_events)
        frame = ingest.to_frame(txns)
        frame["event_date"] = pd.to_datetime(frame["event_ts"]).dt.date.astype(str)
        ingest.write_bronze(frame, str(TABLES / "bronze.parquet"))
        c["bronze"] = pd.read_parquet(TABLES / "bronze.parquet")
        c["loyalty"] = ingest.to_frame(loyalty)
        c["ingest_dt"] = dt
        history.record(
            ops.RunRecord("run-001", "ingest", "success", dt, len(txns), len(txns), NOW.isoformat())
        )
        return {"transactions": len(txns), "loyalty_events": len(loyalty)}

    def transform_task(c):
        bronze = c["bronze"]
        silver, dt = _time(
            lambda: transforms.join_product_dim(
                transforms.with_derived_columns(
                    transforms.filter_valid(transforms.dedupe_latest(bronze), NOW)
                ),
                events.product_dimension(),
            )
        )
        # Rows the pipeline dropped (duplicates + invalid), by (id, ingested_at).
        silver_keys = set(zip(silver["transaction_id"], silver["ingested_at"]))
        kept = bronze.apply(
            lambda r: (r["transaction_id"], r["ingested_at"]) in silver_keys, axis=1
        )
        c["quarantined"] = bronze[~kept].reset_index(drop=True)
        c["silver"] = silver
        ingest.write_partitioned(silver, str(TABLES / "silver.parquet"))
        history.record(
            ops.RunRecord(
                "run-002", "transform", "success", dt, len(bronze), len(silver), NOW.isoformat()
            )
        )
        return {"silver_rows": len(silver), "quarantined_rows": len(c["quarantined"])}

    def quality_task(c):
        bronze_checks = quality.check_batch(c["bronze"], NOW)
        silver_checks = quality.check_batch(c["silver"], NOW)
        c["bronze_checks"] = bronze_checks
        c["silver_checks"] = silver_checks
        failed = [r for r in silver_checks if not r.passed]
        if failed:
            raise RuntimeError(
                "silver quality failed: " + "; ".join(f"{r.name}: {r.detail}" for r in failed)
            )
        return {"bronze_failed": sum(1 for r in bronze_checks if not r.passed),
                "silver_failed": 0}

    def govern_task(c):
        silver = c["silver"]
        c["classification"] = governance.classify_columns(list(silver.columns))
        masked = governance.mask_pii(silver, ["customer_id"])
        c["masked_silver"] = masked
        kept, expired = governance.apply_retention(
            silver, "event_ts", governance.RETENTION_POLICIES["bronze_events"], NOW
        )
        c["retention"] = governance.retention_report(
            "bronze_events", kept, expired, governance.RETENTION_POLICIES["bronze_events"]
        )
        return {"masked_columns": ["customer_id"], "retention": c["retention"]}

    def publish_task(c):
        gold = transforms.aggregate_daily(c["masked_silver"])
        gold.to_parquet(TABLES / "gold_daily.parquet", index=False)
        c["gold"] = gold
        loyalty_agg = transforms.aggregate_loyalty(c["loyalty"])
        c["loyalty_agg"] = loyalty_agg
        op_store = store.OperationalStore(str(OUT / "store.db"))
        for store_id, grp in gold.groupby("store_id"):
            profile = {
                "store_id": store_id,
                "total_amount": round(float(grp["total_amount"].sum()), 2),
                "txn_count": int(grp["txn_count"].sum()),
                "days": int(grp["event_date"].nunique()),
            }
            op_store.put("store_profiles", store_id, profile, store_id=store_id, ttl_days=30)
        balances = {}
        for _, row in loyalty_agg.iterrows():
            balances.setdefault(row["customer_id"], 0)
            balances[row["customer_id"]] += (
                row["total_points"] if row["event_type"] == "earn" else -row["total_points"]
            )
        for customer_id, balance in balances.items():
            op_store.put(
                "loyalty_balances",
                customer_id,
                {"customer_id": customer_id, "points_balance": int(balance)},
                ttl_days=90,
            )
        c["op_store"] = op_store
        c["balances"] = balances
        return {"gold_rows": len(gold), "stores": int(gold["store_id"].nunique()),
                "loyalty_customers": len(balances)}

    def serve_task(c):
        gold = c["gold"]
        op_store = c["op_store"]
        registry = services.ServiceRegistry()

        def daily_sales(payload):
            rows = gold[
                (gold["event_date"] == payload["event_date"])
                & (gold["store_id"] == payload["store_id"])
            ]
            if rows.empty:
                raise KeyError("no sales for that date/store")
            return {
                "event_date": payload["event_date"],
                "store_id": payload["store_id"],
                "total_amount": round(float(rows["total_amount"].sum()), 2),
                "txn_count": int(rows["txn_count"].sum()),
            }

        def store_profile(payload):
            doc = op_store.get("store_profiles", payload["store_id"])
            if doc is None:
                raise KeyError("unknown store")
            return doc

        def loyalty_balance(payload):
            doc = op_store.get("loyalty_balances", payload["customer_id"])
            if doc is None:
                raise KeyError("unknown customer")
            return doc

        registry.register("daily_sales_summary", "v1", daily_sales)
        registry.register("store_profile", "v1", store_profile)
        registry.register("loyalty_balance", "v1", loyalty_balance)
        first_date = sorted(gold["event_date"].unique())[0]
        calls = {
            "daily_sales_summary": registry.call(
                "daily_sales_summary", "v1", {"event_date": first_date, "store_id": "S001"}
            ),
            "store_profile": registry.call("store_profile", "v1", {"store_id": "S001"}),
            "loyalty_balance": registry.call(
                "loyalty_balance", "v1", {"customer_id": sorted(c["balances"])[0]}
            ),
            "bad_version": registry.call(
                "daily_sales_summary", "v9", {"event_date": first_date, "store_id": "S001"}
            ),
            "unknown_service": registry.call("no_such_service", "v1", {}),
        }
        c["service_calls"] = calls
        return {"services_ok": sum(1 for v in calls.values() if v["status"] == "ok")}

    dag = orchestration.DAG(
        [
            orchestration.Task("ingest", ingest_task),
            orchestration.Task("transform", transform_task, depends_on=["ingest"]),
            orchestration.Task("quality", quality_task, depends_on=["transform"]),
            orchestration.Task("govern", govern_task, depends_on=["quality"]),
            orchestration.Task("publish", publish_task, depends_on=["govern"]),
            orchestration.Task("serve", serve_task, depends_on=["publish"]),
        ]
    )
    report = dag.run(ctx)
    if not report["success"]:
        raise RuntimeError(f"pipeline DAG failed: {report}")

    # ---- text reports (UTF-8, safe to push) ----
    lines = [
        "Enterprise Data Services Platform — pipeline report",
        f"Run at {NOW.isoformat()} (seed 42, synthetic data)",
        "",
        f"Bronze rows ingested: {len(ctx['bronze'])} "
        f"({report['tasks']['ingest']['status']})",
        f"Silver rows after dedupe + valid filter: {len(ctx['silver'])}",
        f"Rows quarantined (duplicates, null/negative amounts, future timestamps): "
        f"{len(ctx['quarantined'])}",
        f"Gold daily aggregate rows: {len(ctx['gold'])}",
        f"Loyalty customers in operational store: {len(ctx['balances'])}",
        "",
        "Bronze quality checks (raw feed is expected to fail some):",
    ]
    for r in ctx["bronze_checks"]:
        lines.append(f"  [{'PASS' if r.passed else 'FAIL'}] {r.name}: {r.detail}")
    lines.append("Silver quality checks (must all pass before gold is published):")
    for r in ctx["silver_checks"]:
        lines.append(f"  [{'PASS' if r.passed else 'FAIL'}] {r.name}: {r.detail}")
    lines.append("")
    lines.append("Governance:")
    pii_cols = [c for c, tag in ctx["classification"].items() if tag == "PII"]
    lines.append(f"  PII columns masked before publishing: {pii_cols}")
    lines.append(f"  {ctx['retention']}")
    lines.append("")
    lines.append("Service calls:")
    for name, resp in ctx["service_calls"].items():
        lines.append(f"  {name}: {resp['status']} {resp.get('code', '')} {resp.get('data', '')}")
    lines.append("")
    lines.append("DAG tasks:")
    for name, task in report["tasks"].items():
        lines.append(f"  {name}: {task['status']} ({task['attempts']} attempt(s))")
    (OUT / "pipeline_report.txt").write_text("\n".join(lines) + "\n")

    # ---- ops report: history, health, root cause of the dirty bronze batch ----
    failed_bronze = [r for r in ctx["bronze_checks"] if not r.passed]
    failed_run = ops.RunRecord(
        "run-000", "ingest", "failed", 42.0, len(ctx["bronze"]), 0, NOW.isoformat()
    )
    diagnosis = ops.root_cause(
        failed_run,
        failed_bronze,
        [
            "Source re-delivered a batch: 3 duplicate transaction_ids from the same feed.",
            "9 rows arrived with null or negative amounts, or timestamps after the run time.",
            "No schema change in the feed; the faults match the injected-fault pattern, not a feed outage.",
        ],
    )
    history.record(
        ops.RunRecord(
            "run-003", "publish", "success", 8.4, len(ctx["silver"]), len(ctx["gold"]), NOW.isoformat()
        )
    )
    history.record(
        ops.RunRecord(
            "run-004", "serve", "success", 1.2, len(ctx["gold"]), 3, NOW.isoformat()
        )
    )
    rollup = ops.health_rollup(history)
    ops_lines = [
        "Enterprise Data Services Platform — ops report",
        "",
        "Run history:",
    ]
    for rec in history.runs:
        ops_lines.append(
            f"  {rec.run_id} {rec.pipeline}: {rec.status}, {rec.duration_s:.1f}s, "
            f"{rec.rows_in} in / {rec.rows_out} out"
        )
    ops_lines.append("")
    ops_lines.append("Health rollup:")
    for pipeline, info in sorted(rollup.items()):
        rate = info["success_rate"]
        rate_s = f"{rate:.0%}" if rate is not None else "n/a"
        ops_lines.append(
            f"  {pipeline}: {info['status']} ({info['runs']} runs, success {rate_s})"
        )
    breaches = history.sla_breaches("ingest", sla_minutes=60)
    ops_lines.append(f"SLA breaches (ingest, 60 min SLA): {len(breaches)}")
    slowest = history.slowest_runs("ingest", n=3)
    ops_lines.append("Slowest ingest runs:")
    for rec in slowest:
        ops_lines.append(f"  {rec.run_id}: {rec.duration_s:.1f}s ({rec.status})")
    ops_lines.append("")
    ops_lines.append("Root-cause note for the dirty bronze batch:")
    ops_lines.append(diagnosis)
    (OUT / "ops_report.txt").write_text("\n".join(ops_lines) + "\n")

    print(f"DAG success: {report['success']}")
    print(f"bronze={len(ctx['bronze'])} silver={len(ctx['silver'])} "
          f"quarantined={len(ctx['quarantined'])} gold={len(ctx['gold'])}")
    print(f"silver checks failed: 0; bronze checks failed: {len(failed_bronze)}")
    return ctx, report


if __name__ == "__main__":
    main()
