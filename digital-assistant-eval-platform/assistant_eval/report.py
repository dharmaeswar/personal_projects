"""Regression runner: run the full eval, compare with baseline, gate the release.

Runs every prompt/model update through the same checks — judge scores on
the held-out test set, calibration against human review, conversational
metrics, and the business-impact estimate — then compares with the stored
baseline and applies pass/fail gates. A regression fails the gate so a
worse model never ships on a good-looking score.
"""

import json
import os

from .dataset import build_conversations, split_dev_test
from .impact import build_user_panel, impact_estimate
from .intents import build_taxonomy, failure_analysis
from .judge import calibrate, score_response
from .tasks import offline_online_gap, task_metrics

GATES = {
    "task_success_rate": 0.60,
    "hallucination_rate_max": 0.20,
    "kappa_min": 0.50,
    "containment_rate": 0.60,
}


def run_eval(n_conversations=48, seed=7):
    """Run the full evaluation and return the report dict."""
    conversations = build_conversations(n_conversations, seed)
    dev, test = split_dev_test(conversations)
    # Judge scores are computed on the held-out test set only.
    test_scores = [score_response(c["assistant_response"], c["ground_truth"],
                                  c["expected_action"]) for c in test]
    hallucination_rate = round(
        sum(1 for s in test_scores if s["hallucinated"]) / len(test_scores), 3)
    calibration = calibrate(test)
    metrics = task_metrics(test)
    gap = offline_online_gap([s["overall"] for s in test_scores], test)
    utterances = [c["turns"][0]["text"] for c in conversations]
    taxonomy = build_taxonomy(utterances)
    failures = failure_analysis(conversations)
    impact = impact_estimate(build_user_panel())
    gates = {
        "task_success": metrics["task_success_rate"] >= GATES["task_success_rate"],
        "hallucination": hallucination_rate <= GATES["hallucination_rate_max"],
        "kappa": calibration["kappa"] >= GATES["kappa_min"],
        "containment": metrics["containment_rate"] >= GATES["containment_rate"],
    }
    return {
        "n_conversations": n_conversations,
        "n_dev": len(dev),
        "n_test": len(test),
        "mean_judge_overall_test": round(
            sum(s["overall"] for s in test_scores) / len(test_scores), 3),
        "hallucination_rate_test": hallucination_rate,
        "calibration": calibration,
        "task_metrics": metrics,
        "offline_online_gap": gap,
        "taxonomy_clusters": len(taxonomy),
        "taxonomy": [{"label": t["label"], "size": t["size"]} for t in taxonomy],
        "worst_intents": failures[:3],
        "business_impact": impact,
        "gates": gates,
        "gate_pass": all(gates.values()),
    }


def load_baseline(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def compare_with_baseline(report, baseline):
    """Flag any metric that regressed against the stored baseline."""
    if not baseline:
        return {"baseline": None, "regressions": []}
    regressions = []
    checks = [
        ("task_success_rate", report["task_metrics"]["task_success_rate"],
         baseline["task_metrics"]["task_success_rate"], "higher"),
        ("hallucination_rate_test", report["hallucination_rate_test"],
         baseline["hallucination_rate_test"], "lower"),
        ("kappa", report["calibration"]["kappa"], baseline["calibration"]["kappa"], "higher"),
        ("containment_rate", report["task_metrics"]["containment_rate"],
         baseline["task_metrics"]["containment_rate"], "higher"),
    ]
    for name, now, before, direction in checks:
        regressed = now < before if direction == "higher" else now > before
        if regressed:
            regressions.append({"metric": name, "before": before, "now": now})
    return {"baseline": True, "regressions": regressions}


def write_report(report, json_path, txt_path):
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    lines = [
        "Digital Assistant Eval Report",
        f"Conversations: {report['n_conversations']} (dev {report['n_dev']}, test {report['n_test']})",
        f"Mean judge score (test): {report['mean_judge_overall_test']}",
        f"Hallucination rate (test): {report['hallucination_rate_test']}",
        f"Judge-human kappa: {report['calibration']['kappa']} (agreement {report['calibration']['agreement']}, ECE {report['calibration']['ece']})",
        f"Task success rate: {report['task_metrics']['task_success_rate']}",
        f"Containment rate: {report['task_metrics']['containment_rate']}",
        f"Support deflection rate: {report['task_metrics']['support_deflection_rate']}",
        f"Offline-online gap: {report['offline_online_gap']['gap']}",
        f"Intent taxonomy clusters: {report['taxonomy_clusters']}",
        f"Gates passed: {report['gate_pass']} {report['gates']}",
    ]
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
