#!/usr/bin/env python3
"""Run the retail product-recommendation evaluation and write the report.

Usage: python3 run_retail_product_eval.py [--out retail_product_eval_report.json]
Exit code 0 when every case passes, 1 otherwise (seeded faults should fail).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from genai_validation.retail_product_eval import run_retail_product_eval


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="retail_product_eval_report.json")
    args = parser.parse_args()
    results = run_retail_product_eval()
    Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
    lines = [
        "Retail Product Recommendation Evaluation Report",
        f"Candidate: {results['candidate']}",
        f"Cases evaluated: {results['cases']}",
        f"PASS: {results['passed']}  REVIEW: {results['review']}  "
        f"FAIL: {results['failed']}",
        f"Hallucination rate: {results['hallucination_rate']} "
        f"of {results['recommendations']} recommendations",
    ]
    for r in results["results"]:
        lines.append(f"  {r['id']}: {r['verdict']} (bundle ${r['bundle_total']:.2f})")
        for finding in r["findings"]:
            lines.append(f"    {finding['check']} [{finding['severity']}] "
                         f"{finding['detail']}")
    Path("retail_product_eval_report.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if results["failed"] == 0 and results["review"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
