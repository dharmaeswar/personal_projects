"""Data-engine performance, job diagnosis, self-healing, and integrity.

This module is the local stand-in for the work a Data Foundation engineer
does on the core engines (Apache Spark, Kafka, ClickHouse, Doris in the
TikTok USDS posting): keep partitions sized so reads prune and shuffles
stay small, spot skew before it stalls a stage, explain why a job failed,
decide the safe automatic recovery, and prove a restored copy is identical
to the snapshot it came from.

Everything runs locally on the seeded pipeline data with pandas. Each
function names the Spark operation it mirrors; nothing here claims a
cluster run happened. The failure classifier is rule-based scoring over
stage metrics (exit code, spill, skew, quarantine rate, duration) — it
is a deterministic diagnosis aid, not a trained ML model, and it says so
where it is used.
"""
import hashlib

# Spark defaults this module mirrors.
TARGET_PARTITION_MB = 128
BROADCAST_JOIN_MAX_ROWS = 10_000_000  # spark.sql.autoBroadcastJoinThreshold, 10 MB default, rows here
SKEW_RATIO = 3.0  # a partition holding >3x the mean share is skewed
MAX_AUTO_RETRIES = 3


def recommend_partitions(total_rows, total_bytes, target_partition_mb=TARGET_PARTITION_MB):
    """Recommend a partition count for a stage's output.

    Mirrors `repartition(n)` / `coalesce(n)` and AQE's
    `spark.sql.adaptive.coalescePartitions`: aim for ~128 MB per
    partition so downstream reads prune and no task is tiny or huge.
    Returns (recommended_partitions, bytes_per_partition, note).
    """
    total_rows = int(total_rows)
    total_bytes = int(total_bytes)
    if total_rows <= 0 or total_bytes <= 0:
        return 1, 0, "empty input: single partition"
    target_bytes = target_partition_mb * 1024 * 1024
    n = max(1, round(total_bytes / target_bytes))
    per_partition = total_bytes / n
    if n == 1:
        note = "single partition: output smaller than one target partition"
    elif per_partition > target_bytes * 1.5:
        note = "partitions still oversized: raise partition count or split the stage"
    elif per_partition < target_bytes * 0.25:
        note = "partitions undersized: coalesce to cut task overhead"
    else:
        note = "balanced: partitions near the 128 MB target"
    return n, round(per_partition), note


def detect_skew(partition_rows):
    """Flag skewed partitions from per-partition row counts.

    Mirrors Spark AQE skew-join handling (`spark.sql.adaptive.skewJoin.*`):
    a partition holding more than 3x the mean share of rows is skewed and
    would stall the stage. Returns a list of dicts, one per partition,
    with row count, share, ratio-to-mean, and skewed flag.
    """
    rows = [int(r) for r in partition_rows]
    if not rows:
        return []
    total = sum(rows)
    mean = total / len(rows)
    out = []
    for i, r in enumerate(rows):
        ratio = (r / mean) if mean else 0.0
        out.append(
            {
                "partition": i,
                "rows": r,
                "share": round(r / total, 4) if total else 0.0,
                "ratio_to_mean": round(ratio, 2),
                "skewed": ratio > SKEW_RATIO,
            }
        )
    return out


def broadcast_advice(dim_rows, dim_bytes, threshold_rows=BROADCAST_JOIN_MAX_ROWS):
    """Decide broadcast join vs shuffle join for a dimension.

    Mirrors `spark.sql.autoBroadcastJoinThreshold` (10 MB default):
    a small dimension is broadcast so the join needs no shuffle.
    Returns (strategy, reason).
    """
    if int(dim_rows) <= threshold_rows:
        return "BROADCAST", "dimension fits the broadcast threshold: no shuffle needed"
    return "SHUFFLE", "dimension exceeds the broadcast threshold: shuffle join required"


def diagnose_failure(stage_log):
    """Classify a failed stage from its metrics. Rule-based, deterministic.

    stage_log is a dict: stage, status, exit_code, duration_s,
    spill_mb, max_partition_share, rows_quarantined, rows_in, error.
    Returns a dict with failure_class, evidence list, and recommended
    action. Classes: OOM, SKEW, SHUFFLE_SPILL, DATA_QUALITY, TIMEOUT,
    UNKNOWN. Scoring is plain rules over the metrics — no trained model.
    """
    log = dict(stage_log or {})
    evidence = []
    scores = {"OOM": 0, "SKEW": 0, "SHUFFLE_SPILL": 0, "DATA_QUALITY": 0, "TIMEOUT": 0}

    error = str(log.get("error") or "").lower()
    if "outofmemory" in error or "out of memory" in error or "java heap" in error:
        scores["OOM"] += 3
        evidence.append("error text reports out-of-memory")
    if "shuffle" in error and "spill" in error:
        scores["SHUFFLE_SPILL"] += 2
        evidence.append("error text reports shuffle spill")
    if "timeout" in error or "timed out" in error:
        scores["TIMEOUT"] += 2
        evidence.append("error text reports a timeout")

    spill_mb = float(log.get("spill_mb") or 0)
    if spill_mb > 1024:
        scores["SHUFFLE_SPILL"] += 2
        evidence.append(f"shuffle spill {spill_mb:.0f} MB exceeds 1024 MB")
    elif spill_mb > 256:
        scores["SHUFFLE_SPILL"] += 1
        evidence.append(f"shuffle spill {spill_mb:.0f} MB exceeds 256 MB")

    share = float(log.get("max_partition_share") or 0)
    if share > 0.5:
        scores["SKEW"] += 3
        evidence.append(f"one partition holds {share:.0%} of rows: skew")
    elif share > 0.3:
        scores["SKEW"] += 1
        evidence.append(f"one partition holds {share:.0%} of rows: possible skew")

    rows_in = int(log.get("rows_in") or 0)
    quarantined = int(log.get("rows_quarantined") or 0)
    if rows_in and quarantined / rows_in > 0.1:
        scores["DATA_QUALITY"] += 3
        evidence.append(f"quarantine rate {quarantined / rows_in:.1%} exceeds 10%")
    elif quarantined:
        scores["DATA_QUALITY"] += 1
        evidence.append(f"{quarantined} rows quarantined")

    duration = float(log.get("duration_s") or 0)
    if duration > 3600:
        scores["TIMEOUT"] += 1
        evidence.append(f"stage ran {duration:.0f}s, over one hour")

    failure_class = max(scores, key=scores.get)
    best_score = scores[failure_class]
    if best_score == 0:
        failure_class = "UNKNOWN"
        evidence.append("no metric points at a known failure class")
    actions = {
        "OOM": "retry with more executor memory, then split the stage",
        "SKEW": "salt the skewed key or repartition before the join",
        "SHUFFLE_SPILL": "raise shuffle partitions or spill to faster disk",
        "DATA_QUALITY": "quarantine the bad rows and rerun on the clean set",
        "TIMEOUT": "split the stage and check the upstream source",
        "UNKNOWN": "escalate to the on-call engineer with the stage log",
    }
    return {
        "stage": log.get("stage", "unknown"),
        "failure_class": failure_class,
        "score": best_score,
        "evidence": evidence,
        "recommended_action": actions[failure_class],
    }


def self_heal_plan(diagnosis, attempts_so_far):
    """Decide the automatic recovery for a failed stage.

    Returns (action, reason). At most 3 automatic retries; after that the
    stage escalates instead of looping forever. A data-quality failure
    never retries the same input — it quarantines and reruns clean.
    """
    failure_class = diagnosis.get("failure_class", "UNKNOWN")
    attempts = int(attempts_so_far)
    if attempts >= MAX_AUTO_RETRIES:
        return "ESCALATE", f"{attempts} automatic retries used: hand to on-call"
    if failure_class == "DATA_QUALITY":
        return "QUARANTINE_AND_RERUN", "bad rows quarantined; rerun on the clean set only"
    if failure_class == "UNKNOWN":
        return "ESCALATE", "unknown failure class: do not retry blindly"
    return "RETRY_WITH_FIX", f"attempt {attempts + 1} of {MAX_AUTO_RETRIES}: {diagnosis.get('recommended_action', '')}"


def snapshot_checksum(df, sort_by=None):
    """Deterministic checksum of a frame for disaster-recovery checks.

    Sorts rows (by sort_by, or by all columns) and hashes the canonical
    CSV form, so the same data always hashes the same way regardless of
    row order. Mirrors verifying a restored snapshot against its source.
    """
    if df.empty:
        return hashlib.sha256(b"").hexdigest()
    keys = list(sort_by) if sort_by else sorted(df.columns.tolist())
    ordered = df.sort_values(keys).reset_index(drop=True)
    payload = ordered.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def verify_restore(snapshot_df, restored_df, sort_by=None):
    """Verify a restored copy matches its snapshot exactly.

    Returns a dict with row counts, checksum match, and PASS/FAIL.
    A restore passes only when row counts and checksums both match.
    """
    snap_sum = snapshot_checksum(snapshot_df, sort_by)
    rest_sum = snapshot_checksum(restored_df, sort_by)
    rows_match = len(snapshot_df) == len(restored_df)
    sums_match = snap_sum == rest_sum
    return {
        "snapshot_rows": len(snapshot_df),
        "restored_rows": len(restored_df),
        "rows_match": rows_match,
        "checksum_match": sums_match,
        "verdict": "PASS" if (rows_match and sums_match) else "FAIL",
    }
