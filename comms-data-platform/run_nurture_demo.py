"""Demo: Nurture streaming pipelines + LLM platform data foundations.

Runs the Carvana Nurture additions end to end on synthetic delivery
events: stream them through the topic, process a micro-batch (dedup,
DLQ, late routing, windowed aggregates), checkpoint, then register a
prompt template, log LLM calls with PII redaction and cost accounting,
and build a point-in-time feature snapshot. Prints a JSON summary.
"""

from __future__ import annotations

import json

from comms_platform.llm_platform import (
    LLMCallLog,
    PromptRegistry,
    build_feature_snapshot,
    drift_check,
)
from comms_platform.streaming import (
    Checkpoint,
    DeliveryEvent,
    EventStream,
    process_batch,
)


def main():
    events = []
    for i in range(12):
        events.append(DeliveryEvent(
            event_id=f"evt-{i:02d}",
            message_id=f"msg-{i % 4}",
            campaign_id="nurture-welcome",
            channel=["email", "sms", "push"][i % 3],
            event_type=["sent", "delivered", "opened", "clicked"][i % 4],
            event_ts=3600 + (i // 4) * 3600,
            user_id=f"user-{i % 4}",
        ))
    events.append(events[3])  # re-delivery: dedup drops it
    events.append(DeliveryEvent("evt-bad", "msg-9", "nurture-welcome",
                                "fax", "sent", 7200, "user-9"))  # poison -> DLQ
    events.append(DeliveryEvent("evt-late", "msg-0", "nurture-welcome",
                                "email", "opened", 100, "user-0"))  # late

    stream = EventStream(partitions=3)
    for event in events:
        stream.produce(event)
    batch = stream.consume("nurture-consumer", max_records=100)
    seen: set = set()
    result = process_batch(batch, watermark_ts=3600, seen_ids=seen)
    stream.commit("nurture-consumer", len(batch))
    Checkpoint("nurture_checkpoint.json").save(len(batch), seen)

    registry = PromptRegistry()
    registry.register("nurture_subject", 2,
                      "Hi {name} — your {vehicle} is ready for pickup",
                      ("name", "vehicle"))
    log = LLMCallLog()
    log.log_call("nurture_subject", 2, "claude-sonnet",
                 "Write a subject for ana@example.com about her Civic",
                 "Hi Ana — your Civic is ready for pickup",
                 1200, 320, 410)
    log.log_call("nurture_subject", 2, "claude-sonnet",
                 "Write a subject for bo@example.com about his Accord",
                 "Hi Bo — your Accord is ready for pickup",
                 1150, 300, 390)
    snapshot = build_feature_snapshot(batch, as_of_ts=10800)
    drift = drift_check({"open_rate": 0.40, "click_rate": 0.05},
                        {"open_rate": 0.41, "click_rate": 0.048})

    summary = {
        "streamed_events": len(events),
        "stream_lag_after_commit": stream.lag("nurture-consumer"),
        "accepted": result["accepted"],
        "duplicates_dropped": result["duplicates_dropped"],
        "dlq_rows": len(result["dlq"]),
        "dlq_reasons": sorted({d["reason"] for d in result["dlq"]}),
        "late_events": len(result["late"]),
        "aggregate_windows": len(result["aggregates"]),
        "prompt_rendered": registry.latest("nurture_subject").render(
            name="Ana", vehicle="Civic"),
        "llm_calls": log.summary(),
        "feature_snapshot_users": len(snapshot),
        "drift": drift,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
