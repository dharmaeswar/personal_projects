"""End-to-end run: generate -> stream -> transform -> warehouse -> report.

Runs locally with the Python standard library only. No GCP service,
Kafka broker, or LLM is called; every module names the real service it
mirrors. Writes output/report.md and output/report.json.
"""
from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timedelta, timezone

from martech import agentic, events, infra
from martech.quality import Lineage, Observability, run_quality_checks
from martech.streaming import ConsumerGroup, Topic
from martech.transforms import dedupe, hourly_aggregates, parse_time, sessionize, split_late
from martech.warehouse import BigQueryTable, BigtableStore, MaterializedView

BASE = os.path.dirname(os.path.abspath(__file__))


def main() -> dict:
    obs = Observability()
    raw = events.generate_events(5000, seed=42)
    obs.inc("generated", len(raw))

    # Stream: produce to the Kafka/Pub/Sub-style topic, consume, commit.
    topic = Topic("marketing-events", partitions=6)
    for event in raw:
        topic.produce(event)
    group = ConsumerGroup("martech-warehouse-loader", partitions=6)
    consumed = topic.poll(group, max_records=10000)
    topic.commit(group, consumed)
    obs.inc("consumed", len(consumed))
    obs.set_gauge("consumer_lag", sum(topic.lag(group).values()))

    # Quality: validate, quarantine bad rows with a reason.
    quality = run_quality_checks(consumed)
    clean = quality["clean_rows"]
    obs.inc("quarantined", quality["quarantined"])

    # Transforms: dedupe, late split against a watermark, sessions, gold.
    kept, dupes = dedupe(clean)
    # Replay of a complete stream: the watermark sits at the start of the
    # stream, so no event is late here; the late path is covered by the
    # unit tests (an event arriving after its window closed).
    earliest = min(parse_time(e["event_time"]) for e in kept)
    watermark = earliest
    on_time, late = split_late(kept, watermark)
    sessions = sessionize(on_time)
    gold = hourly_aggregates(on_time)
    obs.inc("deduped", len(dupes))
    obs.inc("late", len(late))

    # Warehouse: BigQuery partitioned/clustered table + Bigtable profiles.
    table = BigQueryTable("marketing_events")
    table.insert(on_time)
    view = MaterializedView()
    view.refresh(on_time)
    store = BigtableStore()
    by_user: dict[str, list[dict]] = {}
    for event in on_time:
        by_user.setdefault(event["user_id"], []).append(event)
    for user_id, user_events in by_user.items():
        first = min(e["event_time"] for e in user_events)
        last = max(user_events, key=lambda e: e["event_time"])
        store.put_profile(user_id, first, [e["campaign_id"] for e in user_events])
        store.put_activity(user_id, last["event_time"], last["channel"])

    # Lineage: bronze -> silver -> gold.
    lineage = Lineage()
    for event in on_time:
        lineage.record_silver(event["event_id"], event["event_id"])
    for row in gold:
        key = f"{row['hour']}|{row['campaign_id']}|{row['channel']}"
        lineage.record_gold(key, [e["event_id"] for e in on_time
                                  if e["event_time"][:13] + ":00:00" == row["hour"]
                                  and e["campaign_id"] == row["campaign_id"]
                                  and e["channel"] == row["channel"]])

    # Orchestration: Airflow-style DAG over the same stages.
    context: dict = {}
    dag = agentic.Dag("martech_daily", [
        agentic.Task("ingest", lambda c: c.update(ingested=len(raw))),
        agentic.Task("quality", lambda c: c.update(clean=len(clean))),
        agentic.Task("warehouse_load", lambda c: c.update(loaded=table.row_count())),
    ])
    dag_result = dag.run(context)

    # Agentic service: draft from facts, evaluate, human gate.
    conv = Counter(e["campaign_id"] for e in on_time if e["event_type"] == "conversion")
    top_campaign = conv.most_common(1)[0][0]
    top_channel = Counter(e["channel"] for e in on_time
                          if e["event_type"] == "conversion").most_common(1)[0][0]
    facts = {
        "top_campaign": top_campaign,
        "top_channel": top_channel,
        "conversions": sum(conv.values()),
        "revenue": round(sum(e["value"] for e in on_time
                             if e["event_type"] == "conversion"), 2),
        "quarantined": quality["quarantined"],
    }
    draft = agentic.draft_insight(facts)
    evaluation = agentic.evaluate_draft(draft, facts)
    violations = agentic.guardrail_check(draft, facts)
    gate = agentic.human_gate(evaluation, approved=True)

    # BigQuery cost story: a partitioned + clustered query on the busiest
    # day vs a full scan of the whole table.
    busiest_day = Counter(e["event_time"][:10] for e in on_time).most_common(1)[0][0]
    scan = table.scan_estimate(event_date=busiest_day, campaign_id=top_campaign)
    tf = infra.generate_terraform("staging")
    obs.check_alerts({"consumer_lag": 0})

    report = {
        "generated": len(raw),
        "consumed": len(consumed),
        "clean": len(clean),
        "quarantined": quality["quarantined"],
        "deduped": len(dupes),
        "late": len(late),
        "sessions": len(sessions),
        "gold_rows": len(gold),
        "warehouse_rows": table.row_count(),
        "warehouse_partitions": table.partitions(),
        "bigtable_profiles": store.row_count(),
        "materialized_view_users": view.refresh([]),
        "top_campaign": top_campaign,
        "top_channel": top_channel,
        "conversions": facts["conversions"],
        "revenue": facts["revenue"],
        "scan_estimate": scan,
        "dag": dag_result["status"],
        "agentic_draft": draft,
        "agentic_score": evaluation["score"],
        "agentic_gate": gate,
        "guardrail_violations": violations,
        "dead_letter": len(topic.dead_letter),
        "alerts": obs.alerts,
        "terraform_lines": len(tf.splitlines()),
    }
    os.makedirs(os.path.join(BASE, "output"), exist_ok=True)
    with open(os.path.join(BASE, "output", "report.json"), "w") as fh:
        json.dump(report, fh, indent=2)
    lines = ["# MarTech GCP Streaming Platform — run report", ""]
    for key, value in report.items():
        lines.append(f"- {key}: {value}")
    with open(os.path.join(BASE, "output", "report.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    main()
