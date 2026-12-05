"""Lakeflow Jobs-style orchestrator: generate -> bronze -> silver -> gold -> serving.

Each step retries once on failure (Lakeflow Jobs retry policy). Every step
writes a run-metrics record (observability) and a lineage entry.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import pandas as pd

from . import embeddings as emb_mod
from . import data_quality as dq_mod
from . import generate as gen
from . import gold as gold_mod
from . import ingest as ingest_mod
from .delta import DeltaTable
from .serving import Lineage, sync_operational_store


def _run_step(fn, name: str, metrics: list) -> dict:
    t0 = time.perf_counter()
    for attempt in (1, 2):
        try:
            result = fn()
            metrics.append({"step": name, "attempt": attempt, "ok": True,
                            "seconds": round(time.perf_counter() - t0, 3)})
            return result
        except Exception as exc:  # noqa: BLE001 - retry once, then surface
            if attempt == 2:
                metrics.append({"step": name, "attempt": attempt, "ok": False,
                                "error": str(exc),
                                "seconds": round(time.perf_counter() - t0, 3)})
                raise
    raise RuntimeError("unreachable")


def run_all(out_dir: Path | str, seed: int = 42) -> dict:
    out_dir = Path(out_dir)
    bronze = out_dir / "bronze"
    silver = out_dir / "silver"
    gold = out_dir / "gold"
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    metrics: list[dict] = []
    lineage = Lineage(out_dir / "lineage.jsonl")
    summary: dict = {"run_id": run_id, "seed": seed}

    def _generate():
        feeds = gen.generate(seed)
        summary["generated"] = {k: len(v) for k, v in feeds.items()}
        return feeds

    feeds = _run_step(_generate, "generate", metrics)

    def _bronze():
        reports = {}
        reports["orders_day1"] = ingest_mod.ingest_batch(
            "orders", feeds["orders_day1"], "orders_day1.csv", bronze, "2026-11-16")
        reports["escrow"] = ingest_mod.ingest_batch(
            "escrow", feeds["escrow"], "escrow_day1.csv", bronze, "2026-11-16")
        reports["parcels"] = ingest_mod.ingest_batch(
            "parcels", feeds["parcels"], "parcels_day1.csv", bronze, "2026-11-16")
        reports["recordings"] = ingest_mod.ingest_batch(
            "recordings", feeds["recordings"], "recordings_day1.csv", bronze, "2026-11-16")
        summary["bronze"] = reports
        # Re-ingest the same file: Auto Loader checkpoint must skip it.
        summary["bronze_replay"] = ingest_mod.ingest_batch(
            "orders", feeds["orders_day1"], "orders_day1.csv", bronze, "2026-11-16")
        return reports

    _run_step(_bronze, "bronze_ingest", metrics)

    bronze_orders = pd.read_parquet(bronze / "orders" / "arrival_date=2026-11-16"
                                    / "orders_day1.parquet")
    bronze_escrow = pd.read_parquet(bronze / "escrow" / "arrival_date=2026-11-16"
                                    / "escrow_day1.parquet")
    bronze_parcels = pd.read_parquet(bronze / "parcels" / "arrival_date=2026-11-16"
                                     / "parcels_day1.parquet")
    bronze_recs = pd.read_parquet(bronze / "recordings" / "arrival_date=2026-11-16"
                                  / "recordings_day1.parquet")

    def _silver():
        res = ingest_mod.build_silver(bronze_orders, feeds["orders_cdc_day2"],
                                      feeds["orders_cdc_day3"], bronze_escrow,
                                      bronze_parcels, bronze_recs, silver)
        summary["silver"] = res
        return res

    _run_step(_silver, "silver_merge", metrics)

    dim = DeltaTable(silver / "dim_title_order")
    current = dim.read()
    current_orders = current[current["_is_current"] == 1].copy()
    escrow_silver = DeltaTable(silver / "fact_escrow").read()

    def _gold():
        res = gold_mod.build_gold(current_orders, escrow_silver,
                                  bronze_parcels, gold)
        summary["gold"] = res
        return res

    _run_step(_gold, "gold_marts", metrics)

    def _serving():
        res = sync_operational_store(current_orders, out_dir / "serving.db")
        summary["serving"] = res
        lineage.record(run_id, "silver/dim_title_order", "serving.db",
                       res["rows_synced"])
        lineage.record(run_id, "silver/dim_title_order", "gold/daily_closing_volume",
                       summary["gold"]["daily_closing_volume_rows"])
        return res

    _run_step(_serving, "serving_sync", metrics)

    def _ai_ready():
        from .mcp_server import TOOLS
        index = emb_mod.build_embedding_index(current_orders, bronze_parcels)
        saved = emb_mod.save_index(index, gold)
        dq = dq_mod.run_checks(current_orders, escrow_silver, bronze_parcels,
                               summary["gold"])
        report = {"embedding_index": saved, "data_quality": dq,
                  "mcp_tools": [t["name"] for t in TOOLS]}
        (out_dir / "ai_ready_report.json").write_text(json.dumps(report, indent=2, default=str))
        summary["ai_ready"] = report
        return report

    _run_step(_ai_ready, "ai_ready", metrics)

    summary["metrics"] = metrics
    summary["lineage_entries"] = len(lineage.entries())
    (out_dir / "run_metrics.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary
