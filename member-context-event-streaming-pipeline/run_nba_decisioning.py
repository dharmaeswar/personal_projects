"""End-to-end NBA demo: build member context, decide next-best-actions,
and report platform health. No real Kafka, Temporal, Drools, Postgres,
or member data is involved — every layer is the local model of the
stack the Humana Senior Platform Engineer - NBA role operates.
"""

import json
import time
from datetime import datetime, timedelta, timezone

from member_context.action_library import ActionLibrary, DecisionHistory
from member_context.contracts import check_quality
from member_context.decisioning import run_nba_batch
from member_context.events import generate_events
from member_context.orchestration import run_pipeline
from member_context.platform_health import collect_health
from member_context.rules_engine import evaluate_rules
from member_context.streaming import build_member_context


def main() -> None:
    manifest, layers = run_pipeline()
    as_of = datetime.fromisoformat(manifest.as_of)
    # Same seeded events the pipeline run used, filtered through the
    # same contract checks, so decisions only ever see valid events.
    quality = check_quality(generate_events(), now=as_of + timedelta(days=1))
    valid = quality.valid
    member_ids = sorted({e.member_id for e in valid})
    contexts = [build_member_context(valid, m, as_of) for m in member_ids]

    # Measure real rule-evaluation latency per member (ms).
    latencies_ms: list[float] = []
    for ctx in contexts:
        started = time.perf_counter()
        evaluate_rules(ctx)
        latencies_ms.append((time.perf_counter() - started) * 1000)

    library = ActionLibrary()
    history = DecisionHistory()
    decisions = run_nba_batch(contexts, as_of, library, history)
    completed = sum(1 for d in decisions if d.status == "COMPLETED")
    health = collect_health(
        consumer_lag=0,  # the pipeline run drained every partition
        dlq_depth=manifest.quarantined,
        rule_latency_ms=latencies_ms,
        decisions_completed=completed,
        decisions_total=len(decisions),
    )

    print(f"Members decided: {len(decisions)}")
    print(f"Completed: {completed}, "
          f"skipped (cooldown): {sum(1 for d in decisions if d.status == 'SKIPPED_COOLDOWN')}, "
          f"failed: {sum(1 for d in decisions if d.status == 'FAILED')}")
    print(f"Platform health: {health.overall}")
    for alert in health.alerts:
        print(f"ALERT: {alert}")
    print()
    print("Sample decisions:")
    for d in decisions[:5]:
        print(json.dumps(d.to_dict(), default=str))
    print()
    print("Health report:")
    print(json.dumps(health.to_dict(), indent=2, default=str))


if __name__ == "__main__":
    main()
