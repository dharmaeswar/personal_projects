"""Benchmark: message-passing GNN vs descriptor-only logistic baseline.

The headline GNN number is a 3-seed ensemble (mean predicted probability
over seeds 0, 1, 2): single-seed results vary on 14 held-out molecules,
so the ensemble is the stable, honest headline. Per-seed numbers are
reported alongside it. Usage: python run_evaluation.py
Writes evaluation_report.txt.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from molgnn.data import load_library, stratified_split
from molgnn.evaluate import compare, evaluate
from molgnn.gnn import DescriptorBaseline, train

HERE = os.path.dirname(os.path.abspath(__file__))
SEEDS = (0, 1, 2)


def main():
    rows = load_library()
    splits = stratified_split(rows)
    models = [train(splits["train"], splits["val"], seed=s)[0] for s in SEEDS]

    def ens_predict(mol):
        return sum(m.predict(mol) for m in models) / len(models)

    per_seed = [evaluate(splits["test"], m.predict) for m in models]
    gnn_metrics = evaluate(splits["test"], ens_predict)
    baseline = DescriptorBaseline(seed=0).fit(splits["train"])
    base_metrics = evaluate(splits["test"], baseline.predict)
    lines = []
    lines.append("Molecular Discovery GNN Agent — evaluation (seeded data)")
    lines.append("Split: train %d / val %d / test %d"
                 % (len(splits["train"]), len(splits["val"]), len(splits["test"])))
    lines.append("Per-seed GNN test accuracy: %s"
                 % ", ".join("%.3f" % m["accuracy"] for m in per_seed))
    lines.append("")
    lines.append("GNN ensemble: accuracy %.3f, ROC-AUC %s, TP %d TN %d FP %d FN %d"
                 % (gnn_metrics["accuracy"], gnn_metrics["roc_auc"],
                    gnn_metrics["tp"], gnn_metrics["tn"],
                    gnn_metrics["fp"], gnn_metrics["fn"]))
    lines.append("Baseline:     accuracy %.3f, ROC-AUC %s, TP %d TN %d FP %d FN %d"
                 % (base_metrics["accuracy"], base_metrics["roc_auc"],
                    base_metrics["tp"], base_metrics["tn"],
                    base_metrics["fp"], base_metrics["fn"]))
    lines.append(compare(gnn_metrics, base_metrics))
    report = "\n".join(lines) + "\n"
    with open(os.path.join(HERE, "evaluation_report.txt"), "w") as f:
        f.write(report)
    print(report)


if __name__ == "__main__":
    main()
