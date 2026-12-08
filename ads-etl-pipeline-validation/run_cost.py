"""Run the ad ETL pipeline and cost every stage of it.

Usage: python run_cost.py

Runs the real bronze -> silver -> gold pipeline on the seeded data in a
temporary database, measures each stage's rows and wall-clock time, then
prices the run with the cost model in ``ads_etl/cost.py`` and writes
``cost_report.txt`` and ``cost_report.json`` in the project root.

Row sizes are measured from the real rows (mean JSON-encoded bytes per
row), not guessed. Dollar rates are the model's illustrative planning
defaults — see ``ads_etl/cost.py`` — not a vendor price list.
"""

from __future__ import annotations

import json
import tempfile
from datetime import date, timedelta
from pathlib import Path

from ads_etl.checks import run_all_checks
from ads_etl.cost import (
    CostRates,
    StageCost,
    build_cost_plan,
    compare_refresh,
)
from ads_etl.data import generate_all
from ads_etl.monitoring import PipelineMetrics, StageTimer
from ads_etl.pipeline import build_gold, build_silver, connect, load_bronze


def _mean_row_bytes(rows: list[dict]) -> float:
    if not rows:
        return 0.0
    return sum(len(json.dumps(r)) for r in rows) / len(rows)


def main() -> None:
    root = Path(__file__).resolve().parent
    data = generate_all()
    campaigns, ads, bronze_events = data["campaigns"], data["ads"], data["events"]

    bronze_bytes = _mean_row_bytes(bronze_events)
    distinct_dates = len({e["event_ts"][:10] for e in bronze_events})

    metrics = PipelineMetrics()
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(Path(tmp) / "cost.db")
        with StageTimer(metrics, "bronze load", len(bronze_events)) as timer:
            load_bronze(conn, campaigns, ads, bronze_events)
            timer.rows_out = len(bronze_events)
        bronze_seconds = metrics.stages[-1].seconds
        with StageTimer(metrics, "bronze checks", len(bronze_events)) as timer:
            run_all_checks(bronze_events, ads, campaigns)
            timer.rows_out = len(bronze_events)
        checks_seconds = metrics.stages[-1].seconds
        with StageTimer(metrics, "silver build", len(bronze_events)) as timer:
            silver, quarantine, _lineage = build_silver(
                conn, bronze_events, ads, campaigns
            )
            timer.rows_out = len(silver)
        silver_seconds = metrics.stages[-1].seconds
        silver_bytes = _mean_row_bytes(silver)
        with StageTimer(metrics, "gold build", len(silver)) as timer:
            gold, _gold_lineage = build_gold(conn, silver)
            timer.rows_out = len(gold)
        gold_seconds = metrics.stages[-1].seconds
        conn.close()

    gold_bytes = _mean_row_bytes(gold)
    # Last-7-days slice of silver: the incremental gold refresh. The
    # window is computed from the latest event date in the data.
    max_date = max(r["event_ts"][:10] for r in silver)
    window_start = (
        date.fromisoformat(max_date) - timedelta(days=6)
    ).isoformat()
    recent = [r for r in silver if r["event_ts"][:10] >= window_start]

    rates = CostRates()
    stages = [
        StageCost(
            name="bronze load",
            rows_scanned=len(bronze_events),
            bytes_per_row=bronze_bytes,
            compute_seconds=bronze_seconds,
            # Ingest reads the whole feed, so partition pruning does not
            # apply here; the gold build below is the prunable read.
            partitions_total=1,
            partitions_scanned=1,
        ),
        StageCost(
            name="bronze checks",
            rows_scanned=len(bronze_events),
            bytes_per_row=bronze_bytes,
            compute_seconds=checks_seconds,
        ),
        StageCost(
            name="silver build",
            rows_scanned=len(bronze_events),
            bytes_per_row=bronze_bytes,
            compute_seconds=silver_seconds,
            rows_dropped=len(quarantine),
        ),
        StageCost(
            name="gold build",
            rows_scanned=len(silver),
            bytes_per_row=silver_bytes,
            compute_seconds=gold_seconds,
            partitions_total=distinct_dates,
            partitions_scanned=distinct_dates,
        ),
    ]
    plan = build_cost_plan(
        stages,
        rates,
        quarantine_rows=len(quarantine),
        bronze_rows=len(bronze_events),
    )

    refresh = compare_refresh(
        full_rows=len(silver),
        changed_rows=len(recent),
        bytes_per_row=silver_bytes,
        full_compute_seconds=gold_seconds,
        rates=rates,
    )

    lines = plan.report_lines()
    lines.append("")
    lines.append(
        f"Gold refresh: full rebuild scans {len(silver)} silver rows "
        f"(${refresh.full_cost:.9f}); an incremental rebuild over the "
        f"last 7 days scans {len(recent)} changed rows "
        f"(${refresh.incremental_cost:.9f}) — saves "
        f"${refresh.savings:.9f} ({refresh.savings_pct:.0%}) per run, "
        f"so the recommendation is: {refresh.recommendation}."
    )
    lines.append(
        f"Partition pruning: gold is partitioned by event_date "
        f"({distinct_dates} partitions); a 7-day dashboard query that "
        f"prunes to 7 partitions pays for 7/{distinct_dates} of a full scan."
    )
    # The seeded run is 254 events, so absolute dollars are fractions of
    # a cent. The model is linear in rows and seconds, so the same plan
    # extrapolates to a production-sized day; the extrapolation is
    # labelled as such and is not a measured run.
    scale = 10_000_000 / len(bronze_events)
    lines.append(
        f"Scale note: at 10,000,000 events/day (linear extrapolation of "
        f"this measured run, x{scale:,.0f}), the pipeline would cost "
        f"${plan.total_cost * scale:.2f} per run, and the incremental "
        f"gold refresh would save "
        f"${refresh.savings * scale:.2f} per run over a full rebuild."
    )
    report = "\n".join(lines) + "\n"
    (root / "cost_report.txt").write_text(report)
    payload = plan.to_dict()
    payload["gold_refresh"] = {
        "full_cost": round(refresh.full_cost, 9),
        "incremental_cost": round(refresh.incremental_cost, 9),
        "savings": round(refresh.savings, 9),
        "savings_pct": round(refresh.savings_pct, 4),
        "changed_rows": len(recent),
        "total_rows": len(silver),
        "recommendation": refresh.recommendation,
    }
    payload["scale_note"] = {
        "events_per_day": 10_000_000,
        "scale_factor": round(scale, 1),
        "scaled_total_cost_per_run": round(plan.total_cost * scale, 2),
        "scaled_incremental_savings_per_run": round(refresh.savings * scale, 2),
        "note": "Linear extrapolation of the measured 254-event run, not a measured run.",
    }
    payload["gold_bytes_per_row"] = round(gold_bytes, 1)
    (root / "cost_report.json").write_text(json.dumps(payload, indent=2))
    print(report)


if __name__ == "__main__":
    main()
