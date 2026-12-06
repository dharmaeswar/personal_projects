"""Demo: LTC fraud-pattern scan over the synthetic claims corpus.

Generates the seeded LTC corpus, runs the classification + anomaly
scan, prints the evaluation summary against the seeded labels, and
shows the grounded RAG explanation for the top flagged claim.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genai_pipeline import fraud


def main():
    run = fraud.run_fraud_scan()
    summary = run["scan"]["summary"]
    print("LTC fraud scan (seeded synthetic corpus)")
    print(f"Claims scanned: {summary['claims_scanned']}")
    print(f"Fraud seeded: {summary['fraud_seeded']}")
    print(f"Flagged: {summary['flagged']} "
          f"(TP {summary['true_positives']}, "
          f"FP {summary['false_positives']}, "
          f"FN {summary['false_negatives']})")
    print(f"Anomalies (|z| >= {fraud.ANOMALY_Z}): {summary['anomalies']}")
    print(f"Precision: {summary['precision']:.4f}  "
          f"Recall: {summary['recall']:.4f}  F1: {summary['f1']:.4f}")
    top = run["top_flagged_claim"]
    explanation = run["explanation"]
    if top and explanation:
        print(f"\nTop flagged claim: {top['claim_id']} "
              f"({top['care_setting']}, "
              f"fraud probability {top['fraud_probability']:.2f}, "
              f"anomaly: {top['anomaly']})")
        print(f"Explanation: {explanation['explanation']}")
        print(f"Citations: {explanation['citations']}  "
              f"Grounded: {explanation['grounded']}")


if __name__ == "__main__":
    main()
