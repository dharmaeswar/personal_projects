"""Run the risk-adjustment demo and write its report.

Usage:  python run_risk_adjustment.py
Builds bronze -> de-identified silver -> SCD2 member dimension -> gold
risk scores as of 2026-11-29 and again as of 2026-06-30 (point-in-time
history), reconciles both runs, and writes risk_adjustment_report.txt
and risk_adjustment_report.json next to this script.
"""

from __future__ import annotations

import json
from pathlib import Path

from lakehouse.risk_adjustment import run_risk_adjustment

BASE = Path(__file__).parent


def main() -> None:
    summary = run_risk_adjustment()
    rec = summary["reconciliation"]
    pit = summary["pit_reconciliation"]
    lines = [
        "RISK-ADJUSTMENT SCORING — POINT-IN-TIME HISTORY & RECONCILIATION REPORT",
        f"Members: {summary['members']}",
        f"Bronze diagnoses: {summary['bronze_diagnoses']} rows; "
        f"silver: {summary['silver_diagnoses']} rows "
        f"({summary['quarantined']} quarantined)",
        "Quarantine reasons: "
        + ", ".join(
            f"{k} {v}" for k, v in sorted(summary["quarantine_reasons"].items())
        ),
        f"Member dimension (SCD2): {summary['dim_rows']} rows",
        "",
        "GOLD RISK SCORES AS OF 2026-11-29",
        f"Members scored: {len(summary['scores'])}; "
        f"diagnoses used: {rec['diagnoses_scored']}; "
        f"total risk score: {summary['audit'][0]['total_risk_score']:.3f}",
        f"Reconciliation: silver {rec['diagnoses_in_window']} vs gold "
        f"{rec['diagnoses_scored']} (difference {rec['difference']}); "
        f"weights {rec['expected_weight_sum']} vs {rec['scored_weight_sum']} "
        f"(difference {rec['weight_difference']})",
        "",
        "POINT-IN-TIME SCORES AS OF 2026-06-30",
        f"Members scored: {len(summary['pit_scores'])}; "
        f"diagnoses used: {pit['diagnoses_scored']}; "
        f"total risk score: {summary['audit'][1]['total_risk_score']:.3f}",
        f"Reconciliation: silver {pit['diagnoses_in_window']} vs gold "
        f"{pit['diagnoses_scored']} (difference {pit['difference']}); "
        f"weights {pit['expected_weight_sum']} vs {pit['scored_weight_sum']} "
        f"(difference {pit['weight_difference']})",
        "",
        "AUDIT LOG (one entry per score run)",
    ]
    for entry in summary["audit"]:
        lines.append(
            f"  {entry['run_id']} as of {entry['as_of']}: "
            f"{entry['members_scored']} members, "
            f"{entry['diagnoses_used']} diagnoses, "
            f"total score {entry['total_risk_score']:.3f}"
        )
    lines += [
        "",
        "REST PAYLOAD SHAPE (first 3 scored members)",
    ]
    for s in summary["payload"]["scores"][:3]:
        lines.append(
            f"  {s['member_key']} {s['plan']}: "
            f"{s['diagnosis_count']} diagnoses, score {s['risk_score']:.3f}"
        )
    text = "\n".join(lines) + "\n"
    (BASE / "risk_adjustment_report.txt").write_text(text)
    payload = {
        "members": summary["members"],
        "bronze_diagnoses": summary["bronze_diagnoses"],
        "silver_diagnoses": summary["silver_diagnoses"],
        "quarantined": summary["quarantined"],
        "quarantine_reasons": summary["quarantine_reasons"],
        "dim_rows": summary["dim_rows"],
        "reconciliation": rec,
        "pit_reconciliation": pit,
        "audit": summary["audit"],
    }
    (BASE / "risk_adjustment_report.json").write_text(
        json.dumps(payload, indent=2) + "\n"
    )
    print(text)


if __name__ == "__main__":
    main()
