"""Imbalanced (fraud-like) evaluation run: score a base model and a
fine-tuned model on the same seeded 2%-positive stream and compare them
at an operating threshold, by score decile, and at the cost-tuned threshold.

Usage: python run_imbalanced_eval.py [--seed N] [--out-dir DIR]
Writes imbalanced_eval_report.json and imbalanced_eval_report.txt into
the out dir (default: this project folder).
"""

import argparse
import json
import os

from finetune.imbalanced import (
    compare_operating,
    decile_capture,
    make_imbalanced_scores,
    tune_threshold,
)

HERE = os.path.dirname(os.path.abspath(__file__))


def run(seed=0, out_dir=None):
    out_dir = out_dir or HERE
    os.makedirs(out_dir, exist_ok=True)

    y, base_scores, tuned_scores = make_imbalanced_scores(seed=seed)
    comparison = compare_operating(y, base_scores, tuned_scores, threshold=0.5)
    tuned_best = tune_threshold(y, tuned_scores)
    base_best = tune_threshold(y, base_scores)
    report = {
        "seed": seed,
        "n": int(len(y)),
        "positives": int(y.sum()),
        "positive_rate": round(float(y.mean()), 4),
        "comparison_at_0.5": comparison,
        "tuned_cost_threshold": tuned_best,
        "base_cost_threshold": base_best,
        "tuned_deciles": decile_capture(y, tuned_scores),
    }
    with open(os.path.join(out_dir, "imbalanced_eval_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    c = comparison
    lines = [
        "Finetuning Evaluation Harness — imbalanced (fraud-like) evaluation",
        f"Seed: {seed}; n={report['n']}, positives={report['positives']} "
        f"({report['positive_rate']:.1%} positive rate)",
        "",
        "At operating threshold 0.50:",
        f"  Base model:    precision {c['base']['precision']:.3f}, "
        f"recall {c['base']['recall']:.3f}, F1 {c['base']['f1']:.3f}, "
        f"flagged {c['base']['flagged']}",
        f"  Fine-tuned:    precision {c['tuned']['precision']:.3f}, "
        f"recall {c['tuned']['recall']:.3f}, F1 {c['tuned']['f1']:.3f}, "
        f"flagged {c['tuned']['flagged']}",
        f"  Delta: recall {c['delta_recall']:+.3f}, precision "
        f"{c['delta_precision']:+.3f}, F1 {c['delta_f1']:+.3f}",
        "",
        f"Cost-tuned threshold (review $25, missed fraud $500): tuned "
        f"{tuned_best['threshold']:.2f} (cost ${tuned_best['cost']:,.0f}) vs base "
        f"{base_best['threshold']:.2f} (cost ${base_best['cost']:,.0f})",
        f"Top-decile fraud capture (fine-tuned): "
        f"{report['tuned_deciles'][0]['capture_share']:.1%} of all fraud in the "
        f"top 10% of scores",
    ]
    with open(os.path.join(out_dir, "imbalanced_eval_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    run(seed=args.seed, out_dir=args.out_dir)
