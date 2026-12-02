"""End-to-end demo run of the shipment streaming pipeline.

Wires every stage together the way the production Dataflow job does:

1. Generate synthetic scan events and publish them to the Pub/Sub topic.
2. Pull, parse, dedupe, normalize; late events go to quarantine.
3. Apply CDC from the shipment master snapshot (backfill, then deltas).
4. Load clean scans into the partitioned warehouse; build the materialized
   view of latest shipment status.
5. Run the Great Expectations-style quality suite and compute the data
   SLIs (freshness / completeness); evaluate alert rules.

Runs locally with the Python standard library only. No GCP service, no
Pub/Sub, Dataflow, Dataproc, or BigQuery account is called.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shipment_stream.cdc import ShipmentMaster  # noqa: E402
from shipment_stream.events import generate_events, parse_event, validate_event  # noqa: E402
from shipment_stream.customer_interactions import (  # noqa: E402
    DimensionalModel,
    dedupe_interactions,
    generate_interactions,
    parse_interaction,
    validate_interaction,
)
from shipment_stream.cost import (  # noqa: E402
    monthly_storage_usd,
    partition_sizes,
    pruning_saving_pct,
    query_cost_usd,
    recommend_slots,
    scan_bytes,
)
from shipment_stream.observability import (  # noqa: E402
    DEFAULT_ALERT_RULES,
    Metrics,
    evaluate_alerts,
)
from shipment_stream.quality import compute_slis, run_all_checks  # noqa: E402
from shipment_stream.topic import InMemoryTopic  # noqa: E402
from shipment_stream.transforms import (  # noqa: E402
    WatermarkTracker,
    dedupe,
    hub_throughput,
    normalize,
    window_aggregate,
)
from shipment_stream.warehouse import PartitionedTable  # noqa: E402


def build_master(n_shipments: int = 100) -> ShipmentMaster:
    """Snapshot backfill of the shipment master (synthetic)."""
    master = ShipmentMaster()
    records = [
        {
            "shipment_id": f"SHIP-{1000 + i:04d}",
            "service_level": "overnight" if i % 3 == 0 else "ground",
            "origin_hub": "MEM",
            "dest_hub": "DFW",
            "ship_date": "2026-11-25",
            "declared_weight_kg": 5.0,
        }
        for i in range(n_shipments)
    ]
    master.backfill(records)
    return master


def run(n_events: int = 200, seed: int = 42, verbose: bool = True) -> dict:
    metrics = Metrics()
    topic = InMemoryTopic("shipment-scans")
    master = build_master()
    warehouse = PartitionedTable()
    watermark = WatermarkTracker(allowed_lateness=timedelta(minutes=10))

    raw_events = generate_events(n_events, seed=seed)
    for raw in raw_events:
        topic.publish(raw, ordering_key=raw["shipment_id"])
    metrics.inc("published", len(raw_events))

    parsed = []
    quarantined = []
    while topic.pending:
        for msg in topic.pull(max_messages=50):
            errors = validate_event(msg.data)
            if errors:
                topic.nack(msg.ack_id)
                quarantined.append((msg.data, "; ".join(errors)))
                metrics.inc("invalid_events")
                continue
            try:
                parsed.append(parse_event(msg.data))
                topic.ack(msg.ack_id)
            except ValueError as exc:
                topic.nack(msg.ack_id)
                quarantined.append((msg.data, str(exc)))
                metrics.inc("invalid_events")
    metrics.inc("dlq_messages", len(topic.dlq))

    unique, duplicates = dedupe(parsed)
    metrics.inc("duplicate_events", len(duplicates))
    clean, bad = normalize(unique)
    quarantined.extend((ev.to_dict(), reason) for ev, reason in bad)
    metrics.inc("quarantined", len(bad))

    on_time, late = [], []
    for ev in clean:
        watermark.observe(ev.event_ts)
        (late if watermark.is_late(ev.event_ts) else on_time).append(ev)
    metrics.inc("late_events", len(late))
    quarantined.extend((ev.to_dict(), "late beyond watermark") for ev in late)

    warehouse.insert(on_time)
    metrics.inc("loaded_rows", len(on_time))

    counts = window_aggregate(on_time)
    throughput = hub_throughput(counts)

    all_rows = [r for rows in warehouse.partitions.values() for r in rows]
    checks = run_all_checks(all_rows, master)
    failed = sum(len(c.failed_rows) for c in checks)
    metrics.inc("quality_failed_rows", failed)

    now = datetime(2026, 11, 26, 0, 0, tzinfo=timezone.utc)
    expected = {hub: 25 for hub in ("MEM", "DFW", "PIT", "IND", "OAK", "EWR", "AFW", "LAX")}
    slis = compute_slis(all_rows, now, expected)
    metrics.set_gauge("completeness_pct", slis.completeness * 100)
    if slis.freshness_minutes is not None:
        metrics.set_gauge("freshness_minutes", slis.freshness_minutes)

    alerts = evaluate_alerts(metrics, DEFAULT_ALERT_RULES)
    status = warehouse.latest_status()

    # 5b. Cost and performance: estimate what the warehouse costs to
    # store and scan, and what partition pruning saves on a one-day
    # query (JD: query tuning, storage choices, slot sizing).
    sizes = partition_sizes(warehouse.partitions)
    dates = sorted(warehouse.partitions)
    pruned = scan_bytes(sizes, dates[:1]) if dates else 0
    cost = {
        "warehouse_bytes": sum(sizes.values()),
        "monthly_storage_usd": monthly_storage_usd(sum(sizes.values())),
        "one_day_scan_bytes": pruned,
        "one_day_scan_usd": query_cost_usd(pruned),
        "full_scan_usd": query_cost_usd(sum(sizes.values())),
        "pruning_saving_pct": pruning_saving_pct(sizes, dates[:1]) if dates else 0.0,
        "slot_recommendation": recommend_slots(
            sum(sizes.values()) / 10**12 * 30  # 30 daily full scans, TB/day
        ),
    }

    # 6. Omni-channel customer interactions: validate, dedupe, and load
    # into the dimensional model (dim_customer, dim_channel, fact table).
    raw_interactions = generate_interactions(120)
    parsed_interactions = []
    for raw in raw_interactions:
        if validate_interaction(raw):
            metrics.inc("invalid_events")
            continue
        parsed_interactions.append(parse_interaction(raw))
    unique_interactions, dup_interactions = dedupe_interactions(
        parsed_interactions
    )
    metrics.inc("duplicate_events", len(dup_interactions))
    dims = DimensionalModel()
    dims.load(unique_interactions)
    metrics.inc("interaction_rows", dims.fact_rows())

    summary = {
        "published": len(raw_events),
        "parsed": len(parsed),
        "duplicates": len(duplicates),
        "quarantined": len(quarantined),
        "late": len(late),
        "loaded_rows": warehouse.total_rows(),
        "partitions": sorted(warehouse.partitions),
        "shipments_tracked": len(status),
        "hub_throughput": throughput,
        "checks_passed": sum(1 for c in checks if c.passed),
        "checks_total": len(checks),
        "quality_failed_rows": failed,
        "freshness_minutes": slis.freshness_minutes,
        "completeness_pct": round(slis.completeness * 100, 1),
        "alerts": [(a.rule, a.severity, a.value) for a in alerts],
        "dlq_size": len(topic.dlq),
        "interaction_events": len(raw_interactions),
        "interaction_rows": dims.fact_rows(),
        "customers_modelled": len(dims.dim_customer),
        "channel_mix": dims.channel_mix(),
        "cost_estimate": cost,
    }
    if verbose:
        for key, value in summary.items():
            print(f"{key}: {value}")
        for c in checks:
            print(f"check {c.name}: {'PASS' if c.passed else 'FAIL'} — {c.detail}")
    return summary


if __name__ == "__main__":
    run()
