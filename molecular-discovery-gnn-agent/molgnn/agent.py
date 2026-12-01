"""Agentic co-scientist workflow over the trained GNN.

Four deterministic agents, each with traced tool calls:
Planner (writes the screening plan and the acceptance bar), Modeler
(trains the GNN and scores a virtual candidate library), Validator
(checks held-out metrics against the bar and the calibration gap),
Reviewer (rejects any drafted claim whose numbers are not in the computed
results). A human approval gate releases the findings: nothing is
reported as a finding until a person approves it.

No LLM is called: the agents are rule-based code with the same
plan -> model -> validate -> review shape an LLM agent system would use,
so the workflow, the traces and the grounding checks are all inspectable.
"""

import numpy as np

from .features import descriptors
from .gnn import train


class ToolTrace:
    def __init__(self):
        self.calls = []

    def record(self, agent, tool, args, outcome):
        self.calls.append({"agent": agent, "tool": tool, "args": args,
                           "outcome": outcome})

    def by_agent(self, agent):
        return [c for c in self.calls if c["agent"] == agent]


class PlannerAgent:
    def plan(self, trace, question, n_candidates, acceptance_bar):
        plan = {"question": question, "n_candidates": n_candidates,
                "acceptance_bar": acceptance_bar}
        trace.record("planner", "write_plan", {"question": question},
                     "plan with acceptance bar %s" % acceptance_bar)
        return plan


class ModelerAgent:
    def train_model(self, trace, train_rows, val_rows, seed=0):
        model, history = train(train_rows, val_rows, seed=seed)
        trace.record("modeler", "train_gnn",
                     {"n_train": len(train_rows), "seed": seed},
                     "final train loss %.4f" % history["train_loss"][-1])
        return model, history

    def score_library(self, trace, model, candidates):
        """Score candidate SMILES; return list of (smiles, note, prob)."""
        scored = []
        for cand in candidates:
            prob = model.predict(cand["mol"])
            scored.append({"smiles": cand["smiles"], "note": cand["note"],
                           "prob": round(float(prob), 3),
                           "descriptors": descriptors(cand["mol"])})
        scored.sort(key=lambda r: r["prob"], reverse=True)
        trace.record("modeler", "score_library",
                     {"n_candidates": len(candidates)},
                     "top score %.3f" % scored[0]["prob"] if scored else "empty")
        return scored


class ValidatorAgent:
    def check(self, trace, test_metrics, acceptance_bar):
        checks = {
            "test_accuracy_at_bar": test_metrics["accuracy"] >= acceptance_bar,
            "test_auc_reported": test_metrics["roc_auc"] is not None,
            "calibration_gap_small": abs(test_metrics["mean_predicted_prob"]
                                         - test_metrics["observed_rate"]) <= 0.35,
        }
        passed = all(checks.values())
        trace.record("validator", "check_metrics",
                     {"bar": acceptance_bar},
                     "passed" if passed else "FAILED: %s" % checks)
        return passed, checks


class ReviewerAgent:
    def review(self, trace, claims, computed):
        """Keep a claim only when every number it cites is in computed.

        claims: list of {"text": str, "numbers": [float, ...]}.
        computed: dict of metric name -> number (or list of numbers).
        A claim is grounded when each of its numbers appears, rounded to
        3 decimals, among the computed values.
        """
        known = set()
        for value in computed.values():
            if isinstance(value, (list, tuple)):
                known.update(round(float(v), 3) for v in value)
            elif isinstance(value, (int, float)):
                known.add(round(float(value), 3))
        kept, rejected = [], []
        for claim in claims:
            if all(round(float(n), 3) in known for n in claim["numbers"]):
                kept.append(claim)
                trace.record("reviewer", "check_claim", {"claim": claim["text"][:40]},
                             "kept")
            else:
                rejected.append(claim)
                trace.record("reviewer", "check_claim", {"claim": claim["text"][:40]},
                             "REJECTED ungrounded")
        return kept, rejected


def ensemble_scores(train_rows, val_rows, candidates, seeds=(0, 1, 2)):
    """Mean/std of GNN scores over 3 seeds, for candidate ranking."""
    all_scores = []
    for seed in seeds:
        model, _h = train(train_rows, val_rows, seed=seed)
        all_scores.append([model.predict(c["mol"]) for c in candidates])
    arr = np.array(all_scores)
    ranked = []
    for i, cand in enumerate(candidates):
        ranked.append({"smiles": cand["smiles"], "note": cand["note"],
                       "mean_prob": round(float(arr[:, i].mean()), 3),
                       "std_prob": round(float(arr[:, i].std()), 3)})
    ranked.sort(key=lambda r: r["mean_prob"], reverse=True)
    return ranked
