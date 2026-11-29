"""Self-service platform: one call runs data-quality checks and model evaluation.

A team using this platform hands over a batch of risk-signal events (and an
optional baseline batch) and gets back a single report: whether the data is
fit to evaluate, the model-evaluation numbers, and a plain-language verdict
for each section. The report renders to JSON and to a readable text summary.
"""

from __future__ import annotations

import json

from .data_quality import quality_gate, run_all_checks
from .evaluation import evaluate


def build_report(events: list[dict], baseline: list[dict] | None = None,
                 threshold: float = 0.5) -> dict:
    """Run the full pipeline: quality checks first, evaluation second.

    Evaluation numbers are still computed when quality fails, but the report
    marks them untrusted so nobody ships a model on bad data.
    """
    checks = run_all_checks(events, baseline)
    gate = quality_gate(checks)
    evaluation = evaluate(events, threshold)
    return {
        "data_quality": {
            "gate_passed": gate,
            "checks": checks,
            "verdict": (
                "Data is fit to evaluate."
                if gate
                else "Data FAILED quality checks — evaluation numbers are untrusted."
            ),
        },
        "model_evaluation": evaluation,
        "evaluation_trusted": gate,
        "threshold": threshold,
    }


def render_text_report(report: dict) -> str:
    """A short human-readable summary of the platform report."""
    lines = ["ON-DEVICE RISK SIGNAL PLATFORM — REPORT", ""]
    dq = report["data_quality"]
    lines.append(f"Data quality gate: {'PASS' if dq['gate_passed'] else 'FAIL'}")
    for check in dq["checks"]:
        lines.append(f"  - {check['check']}: {'pass' if check['passed'] else 'FAIL'}")
    lines.append(f"  Verdict: {dq['verdict']}")
    ev = report["model_evaluation"]
    conf = ev["confusion"]
    lines.append("")
    lines.append(f"Events evaluated: {ev['n_events']} ({ev['fraud_count']} fraud)")
    lines.append(f"ROC-AUC: {ev['roc_auc']}")
    lines.append(
        f"At threshold {conf['threshold']}: precision {conf['precision']}, "
        f"recall {conf['recall']}, F1 {conf['f1']}"
    )
    lines.append(
        f"Confusion: TP {conf['true_positives']}, FP {conf['false_positives']}, "
        f"TN {conf['true_negatives']}, FN {conf['false_negatives']}"
    )
    lines.append("")
    lines.append("Fraud rate and ROC-AUC by device model:")
    for name, metrics in ev["by_device_model"].items():
        lines.append(
            f"  - {name}: n={metrics['count']}, fraud rate {metrics['fraud_rate']}, "
            f"ROC-AUC {metrics['roc_auc']}"
        )
    lines.append("")
    lines.append("Fraud rate and ROC-AUC by channel:")
    for name, metrics in ev["by_channel"].items():
        lines.append(
            f"  - {name}: n={metrics['count']}, fraud rate {metrics['fraud_rate']}, "
            f"ROC-AUC {metrics['roc_auc']}"
        )
    return "\n".join(lines) + "\n"


def write_reports(report: dict, json_path: str, text_path: str) -> None:
    """Write the report as JSON and as a readable text file."""
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    with open(text_path, "w", encoding="utf-8") as handle:
        handle.write(render_text_report(report))
