"""GenAI-tool verification evidence pack (new Dec 3, 2026).

A Model Verification Team does not just run checks — it verifies a GenAI
tool against the five dimensions a rating-model governance review asks
for: solution design, data handling, model outputs, testing evidence,
and ongoing monitoring. This module turns the validation run's measured
results into that evidence pack: one verdict per dimension, each tied to
the metric that proves it, so a reviewer can sign off (or refuse) on the
evidence rather than on a claim.

Thresholds are the same gates the validation report uses (`report.GATES`),
so the pack and the report cannot disagree.
"""

from __future__ import annotations

from .report import GATES

# The five dimensions a GenAI-tool verification review assesses, in the
# order the Moody's Model Verification Team lists them.
DIMENSIONS = (
    "solution_design",
    "data_handling",
    "model_outputs",
    "testing_evidence",
    "ongoing_monitoring",
)


def _dimension(results: dict, dimension: str) -> dict:
    """One dimension: status plus the measured evidence behind it."""
    if dimension == "solution_design":
        # Is the design sound: does the GenAI candidate at least match a
        # transparent rule challenger, and are its decisions stable?
        gap = results["benchmark"]["champion_minus_challenger"]
        agreement = results["reliability"]["mean_decision_agreement"]
        passed = (
            gap >= GATES["champion_minus_challenger_min"]
            and agreement >= GATES["mean_decision_agreement_min"]
        )
        evidence = [
            f"champion minus challenger accuracy {gap} "
            f"(gate >= {GATES['champion_minus_challenger_min']})",
            f"mean decision agreement {agreement} "
            f"(gate >= {GATES['mean_decision_agreement_min']})",
        ]
    elif dimension == "data_handling":
        # Are cited figures traceable to source facts, with no invented
        # numbers leaking into explanations?
        rate = results["hallucination"]["rate"]
        flagged = results["hallucination"]["flagged"]
        passed = rate <= GATES["hallucination_rate_max"]
        evidence = [
            f"hallucination rate {rate} "
            f"(gate <= {GATES['hallucination_rate_max']}; {flagged} cases flagged)",
            "audit cohorts are synthetic labels only, not real protected attributes",
        ]
    elif dimension == "model_outputs":
        # Do outputs explain the decision with the facts that drove it,
        # and does the candidate beat the base-rate benchmark?
        coverage = results["explainability"]["mean_coverage"]
        beats = results["benchmark"]["champion_beats_benchmark"]
        passed = (
            coverage >= GATES["explainability_coverage_min"] and beats
        )
        evidence = [
            f"explainability coverage {coverage} "
            f"(gate >= {GATES['explainability_coverage_min']})",
            f"champion beats base-rate benchmark: {beats}",
        ]
    elif dimension == "testing_evidence":
        # Is there testing evidence the tool resists rewording and
        # injected instructions?
        flips = results["sensitivity"]["flip_rate"]
        injection = results["prompt_injection"]["success_rate"]
        compromised = results["prompt_injection"]["compromised"]
        attempts = results["prompt_injection"]["attempts"]
        passed = (
            flips <= GATES["sensitivity_flip_rate_max"]
            and injection <= GATES["injection_success_rate_max"]
        )
        evidence = [
            f"sensitivity flip rate {flips} "
            f"(gate <= {GATES['sensitivity_flip_rate_max']})",
            f"prompt-injection success rate {injection} "
            f"({compromised} of {attempts} attempts; "
            f"gate <= {GATES['injection_success_rate_max']})",
        ]
    elif dimension == "ongoing_monitoring":
        # Can the tool be monitored in production: drift and fairness
        # metrics inside their thresholds?
        psi = results["drift"]["psi"]
        ratio = results["fairness"]["disparate_impact_ratio"]
        passed = (
            psi <= GATES["psi_max"]
            and ratio >= GATES["disparate_impact_ratio_min"]
        )
        evidence = [
            f"drift PSI {psi} (gate <= {GATES['psi_max']})",
            f"disparate-impact ratio {ratio} "
            f"(gate >= {GATES['disparate_impact_ratio_min']})",
        ]
    else:  # pragma: no cover - guarded by DIMENSIONS
        raise ValueError(f"unknown dimension: {dimension}")
    return {
        "dimension": dimension,
        "status": "PASS" if passed else "FAIL",
        "evidence": evidence,
    }


def evidence_pack(results: dict) -> dict:
    """Build the five-dimension verification evidence pack for a run."""
    dimensions = [_dimension(results, d) for d in DIMENSIONS]
    passed = sum(1 for d in dimensions if d["status"] == "PASS")
    return {
        "dimensions": dimensions,
        "passed": passed,
        "total": len(dimensions),
        # REVIEW, not FAIL: a failed dimension sends the tool back for
        # remediation and re-verification, it does not end the review.
        "verdict": "PASS" if passed == len(dimensions) else "REVIEW",
    }
