"""Demo runner: three investment/risk questions end to end.

Writes workbench_report.json with the answers, citations, traces and any
approvals created. No live model, no network: deterministic and offline.
"""

import json

from workbench.agent import Agent, structured_output
from workbench.observability import log_run

QUESTIONS = [
    "What is the portfolio worth and what is the largest holding?",
    "What is the interest rate risk and duration of the portfolio?",
    "Rebalance NGR back to its target weight.",
]

LOG_PATH = "workbench_runs.jsonl"


def main():
    agent = Agent()
    report = {"runs": [], "pending_approvals": []}
    for question in QUESTIONS:
        result = agent.run(question)
        log_run(LOG_PATH, result)
        out = structured_output(result)
        report["runs"].append(out)
        print("=" * 72)
        print("Q:", question)
        print("A:", out["answer"])
        print("Citations:", ", ".join(out["citations"]) or "none")
        print("Grounded:", out["grounded"], "| Needs approval:", out["needs_approval"])
        for step in out["trace"]:
            print("  - [%s] %s %s" % (step["status"], step["step"], step["detail"]))
    report["pending_approvals"] = agent.approvals.list(status="PENDING")
    with open("workbench_report.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print("=" * 72)
    print("Report written to workbench_report.json")
    print("Pending approvals:", len(report["pending_approvals"]))


if __name__ == "__main__":
    main()
