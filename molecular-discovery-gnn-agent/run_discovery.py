"""Train the molecular GNN, evaluate it, and run the agentic screening.

Usage:
    python run_discovery.py            # findings held for human review
    python run_discovery.py --approve  # human approval gate: release findings

Writes screening_report.txt and screening_report.json.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from molgnn.agent import (ModelerAgent, PlannerAgent, ReviewerAgent,
                          ToolTrace, ValidatorAgent, ensemble_scores)
from molgnn.data import LIBRARY, load_library, stratified_split
from molgnn.evaluate import evaluate
from molgnn.smiles import parse_smiles

HERE = os.path.dirname(os.path.abspath(__file__))

# Virtual candidate library: seeded SMILES not in the training library,
# proposed as new molecules to screen with the trained model.
VIRTUAL_CANDIDATES = [
    ("CC(=O)Nc1ccc(O)cc1", "acetanilide with a phenol group"),
    ("O=C(N)c1ccc(N)cc1", "4-aminobenzamide"),
    ("CC(=O)Nc1ccccc1C", "ortho-methyl acetanilide"),
    ("Fc1ccc(NC(C)=O)cc1C", "fluoro methyl acetanilide"),
    ("O=C(O)c1ccc(NC(C)=O)cc1", "acetamido benzoic acid"),
    ("CC(=O)Nc1ccncc1C", "methyl pyridyl acetamide"),
    ("Nc1ccc(C(=O)N)cc1", "4-aminobenzamide isomer"),
    ("CC(=O)Nc1ccc(Cl)cc1", "4-chloroacetanilide variant"),
    ("O=C(N)Nc1ccc(F)cc1", "fluoro phenylurea"),
    ("CC(=O)Nc1ccc(S(C)=O)cc1", "methylsulfinyl acetanilide"),
    ("O=C(N)c1ccccc1N", "2-aminobenzamide"),
    ("CC(=O)Nc1ccc(Br)cc1", "4-bromoacetanilide"),
]

ACCEPTANCE_BAR = 0.6


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--approve", action="store_true",
                    help="human approval gate: release the findings")
    args = ap.parse_args()

    rows = load_library()
    splits = stratified_split(rows)
    trace = ToolTrace()
    planner = PlannerAgent()
    modeler = ModelerAgent()
    validator = ValidatorAgent()
    reviewer = ReviewerAgent()

    plan = planner.plan(trace, "Rank virtual candidates by predicted potency",
                        len(VIRTUAL_CANDIDATES), ACCEPTANCE_BAR)
    # 3-seed ensemble: single-seed results vary on 14 held-out molecules,
    # so the ensemble (mean probability) is the reported model.
    models = []
    histories = []
    for seed in (0, 1, 2):
        model, history = modeler.train_model(trace, splits["train"],
                                             splits["val"], seed=seed)
        models.append(model)
        histories.append(history)

    def ens_predict(mol):
        return sum(m.predict(mol) for m in models) / len(models)

    test_metrics = evaluate(splits["test"], ens_predict)
    passed, checks = validator.check(trace, test_metrics, ACCEPTANCE_BAR)

    candidates = [{"smiles": s, "note": n, "mol": parse_smiles(s)}
                  for s, n in VIRTUAL_CANDIDATES]
    ranked = ensemble_scores(splits["train"], splits["val"], candidates)
    top3 = ranked[:3]

    computed = dict(test_metrics)
    computed["top_probs"] = [r["mean_prob"] for r in top3]
    computed["train_loss_final"] = round(histories[0]["train_loss"][-1], 4)
    claims = [
        {"text": "Test accuracy %.3f on %d held-out molecules"
                 % (test_metrics["accuracy"], test_metrics["n"]),
         "numbers": [test_metrics["accuracy"], test_metrics["n"]]},
        {"text": "Test ROC-AUC %.3f" % test_metrics["roc_auc"],
         "numbers": [test_metrics["roc_auc"]]},
        {"text": "Top candidate %s scores mean probability %.3f"
                 % (top3[0]["smiles"], top3[0]["mean_prob"]),
         "numbers": [top3[0]["mean_prob"]]},
    ]
    kept, rejected = reviewer.review(trace, claims, computed)

    status = "RELEASED after human approval" if args.approve else "HELD for human review"
    lines = []
    lines.append("Molecular Discovery GNN Agent — screening report")
    lines.append("Status: %s" % status)
    lines.append("")
    lines.append("Library: %d seeded molecules (%d potent)"
                 % (len(rows), sum(r["label"] for r in rows)))
    lines.append("Split: train %d / val %d / test %d"
                 % (len(splits["train"]), len(splits["val"]), len(splits["test"])))
    lines.append("Final train loss (seed 0): %.4f" % histories[0]["train_loss"][-1])
    lines.append("Test: accuracy %.3f, ROC-AUC %s, TP %d TN %d FP %d FN %d"
                 % (test_metrics["accuracy"], test_metrics["roc_auc"],
                    test_metrics["tp"], test_metrics["tn"],
                    test_metrics["fp"], test_metrics["fn"]))
    lines.append("Acceptance bar %.2f: %s %s"
                 % (ACCEPTANCE_BAR, "PASSED" if passed else "FAILED", checks))
    lines.append("")
    lines.append("Top 3 virtual candidates (mean prob over 3 seeds):")
    for r in top3:
        lines.append("  %s (%s): %.3f +/- %.3f"
                     % (r["smiles"], r["note"], r["mean_prob"], r["std_prob"]))
    lines.append("")
    lines.append("Reviewer: %d claims kept, %d rejected" % (len(kept), len(rejected)))
    for c in kept:
        lines.append("  KEPT: " + c["text"])
    for c in rejected:
        lines.append("  REJECTED: " + c["text"])
    lines.append("")
    lines.append("Tool calls traced: %d" % len(trace.calls))
    for call in trace.calls:
        lines.append("  [%s] %s(%s) -> %s" % (call["agent"], call["tool"],
                                              call["args"], call["outcome"]))
    report = "\n".join(lines) + "\n"
    with open(os.path.join(HERE, "screening_report.txt"), "w") as f:
        f.write(report)
    payload = {"status": status, "plan": plan, "test_metrics": test_metrics,
               "checks": checks, "top_candidates": top3,
               "claims_kept": [c["text"] for c in kept],
               "claims_rejected": [c["text"] for c in rejected],
               "tool_calls": trace.calls}
    with open(os.path.join(HERE, "screening_report.json"), "w") as f:
        json.dump(payload, f, indent=1)
    print(report)


if __name__ == "__main__":
    main()
