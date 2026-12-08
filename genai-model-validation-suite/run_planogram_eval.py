#!/usr/bin/env python3
"""Run the planogram-generation evaluation and write the report.

Usage: python3 run_planogram_eval.py [--out planogram_eval_report.json]
Exit code 0 when every proposal passes, 1 otherwise.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from genai_validation.planogram_eval import run_planogram_eval


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="planogram_eval_report.json")
    args = parser.parse_args()
    results = run_planogram_eval()
    Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
    lines = [
        "Planogram Generation Evaluation Report",
        f"Candidate: {results['candidate']}",
        f"Proposals evaluated: {results['proposals']}",
        f"PASS: {results['passed']}  REVIEW: {results['review']}  "
        f"FAIL: {results['failed']}",
        f"Hallucination rate: {results['hallucination_rate']}",
        f"Capacity breach rate: {results['capacity_breach_rate']}",
        f"Human-review queue: {results['human_review_queue']} proposals",
    ]
    for r in results["results"]:
        lines.append(f"  seed {r['seed']}: {r['verdict']} "
                     f"({r['shelf_usage_in']}in of {r['shelf_width_in']}in)")
        for finding in r["findings"]:
            lines.append(f"    {finding['check']} [{finding['severity']}] "
                         f"{finding['detail']}")
    Path("planogram_eval_report.txt").write_text("\n".join(lines) + "\n",
                                                 encoding="utf-8")
    print("\n".join(lines))
    return 0 if results["failed"] == 0 and results["review"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
