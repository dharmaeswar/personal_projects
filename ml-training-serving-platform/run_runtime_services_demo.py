"""AI Runtime Services demo: console -> release -> guarded serve ->
real-time + batch reconcile. All data synthetic.

Registers a model and an agent in the runtime console, promotes the agent
to production, starts a canary release, serves one agent answer through
the governance guardrails (grounding + anomaly + drift), then shows the
real-time stream and the batch job agreeing on the same feature aggregate.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ml_platform.runtime_services import (
    BatchFeatureJob,
    EventStream,
    ReleaseManager,
    RuntimeConsole,
    ServingGuardrails,
    reconcile,
)


def main():
    console = RuntimeConsole()
    console.register("credit-decision", "model", "v3", owner="ai-studio",
                     stage="production")
    agent = console.register("platform-ops-agent", "agent", "v1",
                             owner="ai-studio")
    console.promote("platform-ops-agent")
    console.promote("platform-ops-agent")
    print("console production:", [d.to_dict() for d in console.production()])

    releases = ReleaseManager(console)
    releases.start_release("platform-ops-agent", "v2", share=0.2)
    print("release started: canary 20% to v2")
    releases.complete_release("platform-ops-agent", approved=True)
    print("release complete: platform-ops-agent now",
          console.get("platform-ops-agent").version)

    guard = ServingGuardrails()
    grounding = guard.check_grounding("platform-ops-agent",
                                      claimed_numbers=[7700.0],
                                      evidence_numbers=[7700.0, 1400.0])
    anomaly = guard.check_anomaly("platform-ops-agent", 10.2,
                                  [10.0, 11.0, 9.0, 10.5, 10.2, 9.8, 10.1,
                                   10.4, 9.9, 10.3])
    drift = guard.check_drift("platform-ops-agent", "income",
                              [float(v) for v in range(100)],
                              [float(v) for v in range(100)])
    gate = guard.gate("platform-ops-agent", [grounding, anomaly, drift])
    print("guardrail gate allowed:", gate.allowed, "-", gate.reasons)
    bad = guard.check_grounding("platform-ops-agent", claimed_numbers=[42.0],
                                evidence_numbers=[7700.0, 1400.0])
    print("hallucinated claim blocked:", not bad.allowed, "-", bad.reasons)
    print("audit entries:", len(guard.audit),
          "| blocked:", len(guard.blocked()))

    stream = EventStream()
    for t in range(10):
        stream.append(t, {"amount": 100.0 + t})
    stream_agg = stream.window_aggregate("amount", window_seconds=5, now=9)
    batch_agg = BatchFeatureJob(stream.events).aggregate("amount", start=5, end=9)
    print("stream:", stream_agg, "batch:", batch_agg,
          "reconcile:", reconcile(stream_agg, batch_agg))


if __name__ == "__main__":
    main()
