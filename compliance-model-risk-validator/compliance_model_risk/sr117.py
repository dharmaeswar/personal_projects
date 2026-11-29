"""SR 11-7 validation assessment.

Federal Reserve SR 11-7 organises model validation around three
pillars: conceptual soundness, ongoing monitoring, and outcomes
analysis. This module scores each pillar from the validator's own
evidence — the methodology review checklist, the monitoring metrics,
and the outcomes analysis — and rolls them into one verdict a Model
Risk Office can defend.

Thresholds follow the conventions used elsewhere in this project:
PSI below 0.10 is stable, 0.10-0.25 needs watching, 0.25 and above is
material drift; ROC-AUC 0.70 and KS 0.30 are the acceptance floors.
"""

CONCEPTUAL_CHECKS = (
    "methodology_reviewed",
    "assumptions_documented",
    "data_quality_checked",
    "limitations_logged",
)


def assess_conceptual_soundness(checks):
    """Score the conceptual-soundness pillar from a checklist.

    ``checks`` maps each item in CONCEPTUAL_CHECKS to True/False.
    PASS when every check holds, CONDITIONAL when exactly one is
    missing, FAIL when two or more are missing.
    """
    missing = [c for c in CONCEPTUAL_CHECKS if not checks.get(c, False)]
    total = len(CONCEPTUAL_CHECKS)
    passed = total - len(missing)
    if not missing:
        status = "PASS"
    elif len(missing) == 1:
        status = "CONDITIONAL"
    else:
        status = "FAIL"
    return {
        "pillar": "conceptual_soundness",
        "passed": passed,
        "total": total,
        "missing": missing,
        "status": status,
    }


def assess_ongoing_monitoring(psi_value, drift_pct, days_since_validation, cadence_days):
    """Score the ongoing-monitoring pillar.

    FAIL on material drift (PSI >= 0.25). CONDITIONAL when drift
    needs watching (PSI >= 0.10 or |drift| >= 10%) or validation is
    overdue. PASS otherwise.
    """
    reasons = []
    if psi_value >= 0.25:
        return {
            "pillar": "ongoing_monitoring",
            "psi": psi_value,
            "drift_pct": drift_pct,
            "validation_overdue": days_since_validation > cadence_days,
            "status": "FAIL",
            "reasons": ["PSI at or above 0.25 — material score drift"],
        }
    if psi_value >= 0.10:
        reasons.append("PSI at or above 0.10 — drift needs watching")
    if abs(drift_pct) >= 10.0:
        reasons.append("score mean drift at or above 10%")
    if days_since_validation > cadence_days:
        reasons.append("validation overdue for risk tier")
    return {
        "pillar": "ongoing_monitoring",
        "psi": psi_value,
        "drift_pct": drift_pct,
        "validation_overdue": days_since_validation > cadence_days,
        "status": "CONDITIONAL" if reasons else "PASS",
        "reasons": reasons,
    }


def assess_outcomes(roc_auc, ks, challenger_roc_auc):
    """Score the outcomes-analysis pillar.

    PASS when the champion clears the acceptance floors and the
    challenger does not beat it by more than 0.03 ROC-AUC.
    CONDITIONAL when the champion is close but below a floor.
    FAIL when the champion is materially below a floor.
    """
    reasons = []
    if roc_auc < 0.70:
        reasons.append(f"ROC-AUC {roc_auc:.3f} below 0.70 acceptance floor")
    if ks < 0.30:
        reasons.append(f"KS {ks:.3f} below 0.30 acceptance floor")
    if challenger_roc_auc > roc_auc + 0.03:
        reasons.append("challenger beats champion ROC-AUC by more than 0.03")
    if roc_auc < 0.60 or ks < 0.20:
        status = "FAIL"
    elif reasons:
        status = "CONDITIONAL"
    else:
        status = "PASS"
    return {
        "pillar": "outcomes_analysis",
        "roc_auc": roc_auc,
        "ks": ks,
        "challenger_roc_auc": challenger_roc_auc,
        "status": status,
        "reasons": reasons,
    }


def sr117_assessment(conceptual, monitoring, outcomes):
    """Roll the three pillar assessments into one SR 11-7 verdict.

    FAIL if any pillar fails, CONDITIONAL if any pillar is
    conditional, PASS only when all three pass.
    """
    pillars = [conceptual, monitoring, outcomes]
    statuses = [p["status"] for p in pillars]
    if "FAIL" in statuses:
        verdict = "FAIL"
    elif "CONDITIONAL" in statuses:
        verdict = "CONDITIONAL"
    else:
        verdict = "PASS"
    findings = []
    for p in pillars:
        for key in ("missing", "reasons"):
            for item in p.get(key, []):
                findings.append(f"{p['pillar']}: {item}")
    return {
        "verdict": verdict,
        "pillars": {
            "conceptual_soundness": conceptual,
            "ongoing_monitoring": monitoring,
            "outcomes_analysis": outcomes,
        },
        "findings": findings,
    }
