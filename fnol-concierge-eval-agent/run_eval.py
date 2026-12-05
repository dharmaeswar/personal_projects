"""Run the golden-set eval: baseline vs hardened model, print the gate report,
and write eval_report.json."""

import argparse
import json

from fnol_agent.evals import compare_models, run_golden_set
from fnol_agent.model import SimulatedLLM


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=["baseline", "hardened", "both"],
                        default="both")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    if args.model == "both":
        report = compare_models(seed=args.seed)
    else:
        report = run_golden_set(
            SimulatedLLM(seed=args.seed, miss_rate=0.25, mode=args.model))

    with open("eval_report.json", "w") as fh:
        json.dump(report, fh, indent=2)

    def show(name, result):
        print(f"{name}: mean judge {result['mean_judge_score']}, "
              f"grounding failures {result['grounding_failures']}, "
              f"p95 latency {result['p95_turn_latency_ms']} ms, "
              f"gate {result['gate']}")
        for case in result["cases"]:
            print(f"  {case['case']}: judge {case['judge_score']}, "
                  f"handoff {case['handoff']} (expected {case['expected_handoff']}), "
                  f"claim {case['claim_id']}, failures {case['failures']}")
        print(f"  failure buckets: {result['failure_buckets']}")

    if args.model == "both":
        show("baseline", report["baseline"])
        show("hardened", report["hardened"])
    else:
        show(args.model, report)
    print("Wrote eval_report.json")


if __name__ == "__main__":
    main()
