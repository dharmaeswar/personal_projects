"""Demo: lineage + feature data-quality gates + promotion gate.

Added Dec 21, 2026 for the Snap ML Platform Experience role (R0047736).
Synthetic data only; standard library only.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ml_platform.platform_experience import (
    LineageGraph,
    PipelineDAG,
    check_feature_batch,
    evaluate_promotion,
)


def main():
    graph = LineageGraph()
    graph.add_node("events_ds", "dataset", owner="ml-platform")
    graph.add_node("user_features", "feature_view", ttl_seconds=3600)
    graph.add_node("run_42", "training_run", framework="synthetic")
    graph.add_node("rec_model_v3", "model_version")
    graph.add_node("rec_endpoint", "endpoint")
    graph.add_node("chat_agent", "agent")
    for src, dst in [("events_ds", "user_features"),
                     ("user_features", "run_42"),
                     ("events_ds", "run_42"),
                     ("run_42", "rec_model_v3"),
                     ("rec_model_v3", "rec_endpoint"),
                     ("rec_endpoint", "chat_agent")]:
        graph.add_edge(src, dst)
    print("ancestors of rec_model_v3:", sorted(graph.ancestors("rec_model_v3")))
    print("impact of events_ds:      ", sorted(graph.impact("events_ds")))
    print("lineage fingerprint:      ", graph.fingerprint()[:16], "...")

    rows = [{"user_age_days": 30.0 + i, "click_rate_7d": 0.1,
             "feature_ts": 1000 + i, "label_ts": 2000 + i,
             "event_ts": 5000} for i in range(1000)]
    gates = check_feature_batch(
        rows, expected_columns=["user_age_days", "click_rate_7d"],
        max_age_seconds=600, now=5300)
    for gate in gates:
        print(f"gate {gate.name:14s} {'PASS' if gate.passed else 'FAIL'}  {gate.detail}")

    dag = PipelineDAG()
    dag.add_step("ingest", lambda: "1000 rows")
    dag.add_step("featurize", lambda: "feature view written",
                 depends_on=["ingest"])
    dag.add_step("train", lambda: "run_42 done", depends_on=["featurize"])
    print("pipeline:", dag.run())

    decision = evaluate_promotion(
        graph, "rec_model_v3", gate_results=gates,
        candidate_metric=0.812, production_metric=0.790,
        min_improvement=0.005)
    print("promotion:", "APPROVED" if decision.passed else "REFUSED",
          "-", decision.detail)


if __name__ == "__main__":
    main()
