"""Behavioral-event platform patterns (added Dec 12, 2026 for a Data
Engineer - Platform role: schema modeling, orchestration, abstractions,
workload efficiency, reliability/observability).

Local, stdlib-only models of the patterns a Delta Lake / Spark / Airflow
platform uses — no Spark cluster, Airflow service or Delta runtime is
involved, and nothing here claims otherwise:

- Data contracts for consented behavioral events (purchases, store visits,
  ad impressions) with privacy gates: no consent, no downstream use.
- Schema-evolution compatibility checks (backward/forward/full) so a
  producer change cannot silently break consumers.
- One-job-per-partition planning with idempotent partition keys, plus
  push/pull and batch/streaming pattern selection.
- Dependency graph + metadata/lineage registry with cycle detection.
- Wall-clock / cost estimation per partition to pick partition sizing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

EVENT_TYPES = {"purchase", "store_visit", "ad_impression", "page_view"}
REQUIRED_FIELDS = ("event_id", "user_id", "event_type", "event_time", "consent")


@dataclass
class ContractResult:
    accepted: list = field(default_factory=list)
    quarantined: list = field(default_factory=list)  # (event, reason)


def validate_events(events):
    """Apply the behavioral-event data contract; quarantine, never drop."""
    result = ContractResult()
    seen = set()
    for event in events:
        reason = None
        for name in REQUIRED_FIELDS:
            if event.get(name) in (None, ""):
                reason = f"missing:{name}"
                break
        if reason is None and event["event_type"] not in EVENT_TYPES:
            reason = "unknown:event_type"
        if reason is None and event["consent"] is not True:
            reason = "privacy:no-consent"
        if reason is None and event["event_id"] in seen:
            reason = "duplicate:event_id"
        if reason is None and event["event_type"] == "purchase" \
                and not (isinstance(event.get("amount"), (int, float))
                         and event["amount"] >= 0):
            reason = "invalid:amount"
        if reason:
            result.quarantined.append((event, reason))
        else:
            seen.add(event["event_id"])
            result.accepted.append(event)
    return result


def schema_compatibility(old, new):
    """old/new: {column: (type, nullable)}. Returns dict of verdicts.

    Backward: new readers can read old data (added columns must be
    nullable or defaulted; nothing removed or retyped).
    Forward: old readers can read new data (no column removed that old
    readers require; added columns are ignored by old readers).
    """
    removed = set(old) - set(new)
    added = set(new) - set(old)
    retyped = {c for c in set(old) & set(new) if old[c][0] != new[c][0]}
    tightened = {c for c in set(old) & set(new)
                 if old[c][1] and not new[c][1]}
    backward = not removed and not retyped and not tightened and all(
        new[c][1] for c in added)
    forward = not retyped and all(old[c][1] for c in removed)
    return {"backward": backward, "forward": forward,
            "full": backward and forward,
            "added": sorted(added), "removed": sorted(removed),
            "retyped": sorted(retyped), "tightened": sorted(tightened)}


def plan_partitions(dates, sources):
    """One job per (source, date) partition, deterministic + idempotent."""
    jobs = []
    for source in sorted(sources):
        for date in sorted(dates):
            jobs.append({"job_id": f"{source}:{date}", "source": source,
                         "partition_date": date,
                         "output": f"silver/{source}/dt={date}"})
    return jobs


def choose_pattern(latency_minutes, source_pushes, exactly_once_needed):
    """Pick an ingestion pattern from the platform toolbox."""
    if latency_minutes < 5:
        return "streaming"
    if source_pushes:
        return "push-batch" if not exactly_once_needed else "push-batch-dedup"
    return "pull-batch"


def topo_order(graph):
    """graph: {node: [dependencies]}. Raises ValueError on cycles/unknown."""
    order, state = [], {}

    def visit(node):
        if node not in graph:
            raise ValueError(f"unknown dependency: {node}")
        if state.get(node) == "done":
            return
        if state.get(node) == "visiting":
            raise ValueError(f"cycle at: {node}")
        state[node] = "visiting"
        for dep in graph[node]:
            visit(dep)
        state[node] = "done"
        order.append(node)

    for node in sorted(graph):
        visit(node)
    return order


def lineage(graph, target):
    """All upstream ancestors of target, in dependency order."""
    seen = []

    def walk(node):
        for dep in graph.get(node, []):
            if dep not in seen:
                walk(dep)
                seen.append(dep)

    walk(target)
    return seen


def estimate_partition(rows, bytes_per_row, cost_per_gb=0.023,
                       rows_per_second=200_000):
    """Wall-clock and storage-cost estimate for one partition job."""
    if rows < 0 or bytes_per_row <= 0:
        raise ValueError("rows >= 0 and bytes_per_row > 0 required")
    gb = rows * bytes_per_row / 1e9
    return {"rows": rows, "gb": round(gb, 6),
            "seconds": round(rows / rows_per_second, 3),
            "storage_cost_usd": round(gb * cost_per_gb, 6)}


def recommend_partition_rows(target_seconds=600, rows_per_second=200_000):
    """Rows per partition so one job lands near the target wall clock."""
    return int(target_seconds * rows_per_second)
