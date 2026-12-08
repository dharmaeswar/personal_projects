"""Demo: train a model, then analyse where it fails and why.

Added Dec 8, 2026 for the Centene Machine Learning Engineer II application
(req 1679007-2): the JD asks the engineer to analyse model errors and design
strategies to overcome them, and to explore and visualise data to verify
data quality. This demo runs both steps on the platform's synthetic data:
a per-segment error breakdown with a strategy for each worst segment, and a
text histogram of a feature's distribution.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ml_platform.data import generate_applications
from ml_platform.error_analysis import (
    distribution_summary,
    error_breakdown,
    overall_error_rate,
    suggest_strategies,
    worst_segments,
)
from ml_platform.training import train_pipeline


def main():
    model, metrics, _ = train_pipeline(n_train=2000, n_test=500, seed=42)
    print(f"trained model: accuracy {metrics['accuracy']:.4f}, "
          f"AUC {metrics['auc']:.4f}")
    rows = generate_applications(500, seed=123)
    overall = overall_error_rate(model, rows)
    print(f"overall error rate on 500 held-out rows: {overall:.4f}")

    for feature in ("debt_ratio", "income"):
        print(f"\n-- error breakdown by {feature} --")
        breakdown = error_breakdown(model, rows, feature, bins=4)
        for s in breakdown:
            print(f"  {s['bin']}: n={s['n']} errors={s['errors']} "
                  f"rate={s['error_rate']:.4f} "
                  f"FP={s['false_positives']} FN={s['false_negatives']}")
        for segment in worst_segments(breakdown, overall, min_n=20):
            print(f"  worst segment {segment['bin']} "
                  f"(rate {segment['error_rate']:.4f} vs overall {overall:.4f}):")
            for strategy in suggest_strategies(segment):
                print(f"    - {strategy}")

    print("\n-- distribution of debt_ratio (data-quality check) --")
    summary = distribution_summary(rows, "debt_ratio", bins=10)
    print(f"  n={summary['n']} min={summary['min']} "
          f"max={summary['max']} mean={summary['mean']}")
    for line in summary["histogram"]:
        print(f"  {line}")


if __name__ == "__main__":
    main()
