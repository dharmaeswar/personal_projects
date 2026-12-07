"""Run the data-engine checks over the real seeded pipeline and report.

Builds the real pipeline (240 seeded raw rows -> dedup -> quality filter
-> derived columns -> daily gold aggregates), then runs the engine module
on its measured outputs: partition sizing, skew detection, broadcast
advice for the product dimension, failure diagnosis on hand-built stage
logs, self-healing decisions, and a snapshot/restore integrity check on
the cleansed layer. Writes engine_report.txt.
"""
from pathlib import Path

import pandas as pd

from spark_pipeline.data import PRODUCT_DIM, generate_raw
from spark_pipeline.engine import (
    broadcast_advice,
    detect_skew,
    diagnose_failure,
    recommend_partitions,
    self_heal_plan,
    snapshot_checksum,
    verify_restore,
)
from spark_pipeline.transforms import (
    aggregate_daily,
    dedupe_latest,
    filter_valid,
    join_product_dim,
    with_derived_columns,
)

HERE = Path(__file__).resolve().parent


def main():
    raw = generate_raw()
    deduped, n_dupes = dedupe_latest(raw)
    valid, invalid = filter_valid(deduped)
    derived = with_derived_columns(valid)
    enriched = join_product_dim(derived)
    gold = aggregate_daily(enriched)

    lines = []
    lines.append("PySpark Pipeline Validation - Data Engine Report")
    lines.append("=" * 60)
    lines.append(f"raw={len(raw)} duplicates={n_dupes} quarantined={len(invalid)} cleansed={len(valid)} gold={len(gold)}")
    lines.append("")

    # 1. Partition sizing on the cleansed layer (real measured bytes).
    total_bytes = int(valid.memory_usage(deep=True).sum())
    n, per_part, note = recommend_partitions(len(valid), total_bytes)
    lines.append("Partition sizing (cleansed layer, Spark repartition/coalesce, 128 MB target)")
    lines.append(f"  rows={len(valid)} bytes={total_bytes} recommended_partitions={n} bytes_per_partition={per_part}")
    lines.append(f"  note: {note}")
    lines.append("")

    # 2. Skew: real per-region partition shares, plus a planted skewed case.
    region_counts = enriched.groupby("region").size().tolist()
    real_skew = detect_skew(region_counts)
    lines.append("Skew check (real per-region partitions)")
    for p in real_skew:
        lines.append(f"  partition {p['partition']}: rows={p['rows']} share={p['share']} ratio={p['ratio_to_mean']} skewed={p['skewed']}")
    planted = detect_skew([400, 40, 30, 30])
    skewed = [p for p in planted if p["skewed"]]
    lines.append(f"Planted skewed case [400, 40, 30, 30]: {len(skewed)} skewed partition(s), max share={max(p['share'] for p in planted)}")
    lines.append("")

    # 3. Broadcast advice for the 4-row product dimension.
    strategy, reason = broadcast_advice(len(PRODUCT_DIM), int(PRODUCT_DIM.memory_usage(deep=True).sum()))
    lines.append(f"Join advice (product dimension, {len(PRODUCT_DIM)} rows): {strategy} - {reason}")
    lines.append("")

    # 4. Failure diagnosis on three hand-built stage logs.
    stage_logs = [
        {"stage": "shuffle_join", "status": "FAILED", "exit_code": 137, "duration_s": 420,
         "spill_mb": 2048, "max_partition_share": 0.12, "rows_quarantined": 0, "rows_in": 10000,
         "error": "Executor lost: java.lang.OutOfMemoryError: Java heap space"},
        {"stage": "keyed_agg", "status": "FAILED", "exit_code": 1, "duration_s": 900,
         "spill_mb": 120, "max_partition_share": 0.62, "rows_quarantined": 0, "rows_in": 50000,
         "error": "stage failed: task straggler on skewed key"},
        {"stage": "quality_gate", "status": "FAILED", "exit_code": 1, "duration_s": 95,
         "spill_mb": 0, "max_partition_share": 0.25, "rows_quarantined": 900, "rows_in": 5000,
         "error": "quality gate failed: quarantine rate above threshold"},
    ]
    lines.append("Failure diagnosis (rule-based scoring over stage metrics)")
    plans = []
    for log in stage_logs:
        diag = diagnose_failure(log)
        action, reason = self_heal_plan(diag, attempts_so_far=0)
        plans.append((diag, action))
        lines.append(f"  {diag['stage']}: class={diag['failure_class']} score={diag['score']}")
        for ev in diag["evidence"]:
            lines.append(f"    evidence: {ev}")
        lines.append(f"    recommended: {diag['recommended_action']}")
        lines.append(f"    self-heal: {action} - {reason}")
    lines.append("")

    # 5. Disaster-recovery integrity: snapshot the cleansed layer, restore it, verify.
    checksum = snapshot_checksum(valid, sort_by=["event_id"])
    restored = valid.sample(frac=1.0, random_state=7).reset_index(drop=True)  # same rows, shuffled order
    verdict = verify_restore(valid, restored, sort_by=["event_id"])
    corrupted = restored.copy()
    corrupted.loc[corrupted.index[0], "amount"] = 999999.99
    corrupt_verdict = verify_restore(valid, corrupted, sort_by=["event_id"])
    lines.append("Disaster-recovery integrity (cleansed layer snapshot vs restore)")
    lines.append(f"  snapshot checksum: {checksum[:16]}...")
    lines.append(f"  shuffled restore: rows {verdict['snapshot_rows']} vs {verdict['restored_rows']}, "
                 f"checksum_match={verdict['checksum_match']}, verdict={verdict['verdict']}")
    lines.append(f"  corrupted restore: checksum_match={corrupt_verdict['checksum_match']}, verdict={corrupt_verdict['verdict']}")
    lines.append("")

    report = "\n".join(lines)
    out = HERE / "engine_report.txt"
    out.write_text(report)
    print(report)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
