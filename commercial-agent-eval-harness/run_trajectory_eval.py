"""Run trajectory scenarios, calibrate judge vs human labels, write report."""
import json
from agent_eval.trajectory import run_scenarios, calibrate, diff_runs

def main():
    names = [f"scenario-{i}" for i in range(6)]
    results = run_scenarios(names, concurrency=3, flaky={"scenario-2"})
    # Human labels for the same scenarios (synthetic fixture): all pass.
    cal = calibrate([r["score"] for r in results], [1] * len(results))
    report = {"scenarios": [{"scenario": r["scenario"], "score": r["score"],
                             "attempts": r["attempts"], "tool_calls": r["tool_calls"],
                             "span_count": r["spans"]["span_count"]} for r in results],
              "judge_calibration": cal,
              "example_diff": diff_runs(results[0]["tool_calls"],
                                        ["create_ticket", "delete_ticket", "close_ticket"])}
    with open("trajectory_report.json", "w") as f: json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
