"""Monthly monitoring pack: run every check and render the verdict.

The pack mirrors what an Underwriting & Product AI monitoring report
carries: drift (PSI/KS), stability (score mean, decision mix, override
rate), fairness (adverse impact, equal opportunity), and post-issue
experience (actual-to-expected claims, lapse). Verdicts:

* PASS — no watch/review flag anywhere.
* WATCH — at least one watch flag, no review/action flag.
* ACTION — at least one review flag or a PSI action verdict.

Every finding names the check, the number, and the threshold it
crossed, so the pack reads as a governance document, not a dump.
"""
from __future__ import annotations

import json

from .data import Application, approval_rate, decision_mix
from .drift import feature_drift, psi_verdict
from .fairness import fairness_report
from .postissue import actual_to_expected, early_claim_rate, lapse_by_decision
from .stability import decision_mix_stability, override_rate, score_stability


def run_monitor(reference: list[Application],
                current: list[Application], month: str) -> dict:
    ref_scores = [a.risk_score for a in reference]
    cur_scores = [a.risk_score for a in current]
    drift = feature_drift(ref_scores, cur_scores, "risk_score")
    stability = {
        "score": score_stability(reference, current),
        "decision_mix": decision_mix_stability(reference, current),
        "overrides": override_rate(current),
    }
    fairness = fairness_report(current)
    post_issue = {
        "actual_to_expected": actual_to_expected(current),
        "lapse_by_decision": lapse_by_decision(current),
        "early_claim_rate": early_claim_rate(current),
    }
    findings: list[str] = []
    if drift["verdict"] == "action":
        findings.append(
            f"Risk-score PSI {drift['psi']} exceeds the 0.25 action "
            "threshold — revalidate the model on the current mix.")
    elif drift["verdict"] == "watch":
        findings.append(
            f"Risk-score PSI {drift['psi']} is in the 0.10–0.25 watch band.")
    if stability["score"]["flag"] == "watch":
        findings.append(
            f"Mean risk score shifted "
            f"{stability['score']['mean_shift']} from reference "
            f"({stability['score']['reference_mean']} -> "
            f"{stability['score']['current_mean']}).")
    if stability["decision_mix"]["flag"] == "watch":
        findings.append(
            "Decision mix moved: worst shift "
            f"{stability['decision_mix']['worst_shift']} in one class.")
    if stability["overrides"]["flag"] == "watch":
        findings.append(
            f"Override rate {stability['overrides']['override_rate']} "
            "is at or above the 0.08 watch threshold.")
    for check in fairness:
        if check["flag"] == "review":
            key = check.get("air", check.get("eod"))
            findings.append(
                f"Fairness review: {check['attribute']} "
                f"{'AIR' if 'air' in check else 'EOD'} = {key} "
                "(threshold 0.80 / 0.10).")
    if post_issue["actual_to_expected"]["flag"] == "review":
        ae = post_issue["actual_to_expected"]["ae_ratio"]
        findings.append(
            f"Actual-to-expected claims {ae} is outside 0.80–1.25 — "
            "risk classification may be mis-calibrated.")

    verdict = "PASS"
    if findings:
        verdict = "WATCH"
    if (drift["verdict"] == "action"
            or any(c["flag"] == "review" for c in fairness)
            or post_issue["actual_to_expected"]["flag"] == "review"):
        verdict = "ACTION"

    return {
        "month": month,
        "verdict": verdict,
        "n_reference": len(reference),
        "n_current": len(current),
        "approval_rate": round(approval_rate(current), 4),
        "decision_mix": decision_mix(current),
        "drift": drift,
        "stability": stability,
        "fairness": fairness,
        "post_issue": post_issue,
        "findings": findings,
    }


def render_markdown(pack: dict) -> str:
    lines = [
        f"# Underwriting Model Monitoring Pack — {pack['month']}",
        "",
        f"**Verdict: {pack['verdict']}** — "
        f"{pack['n_current']} applications monitored against "
        f"{pack['n_reference']} reference applications.",
        "",
        f"Approval rate: {pack['approval_rate']:.1%} | "
        "Decision mix: " + ", ".join(
            f"{k} {v:.1%}" for k, v in pack["decision_mix"].items()),
        "",
        "## Drift",
        "",
        f"Risk-score PSI: {pack['drift']['psi']} "
        f"({pack['drift']['verdict']}), KS: {pack['drift']['ks']}.",
        "",
        "## Stability",
        "",
        f"Mean risk score {pack['stability']['score']['reference_mean']} -> "
        f"{pack['stability']['score']['current_mean']} "
        f"(shift {pack['stability']['score']['mean_shift']}).",
        f"Decision-mix worst shift: "
        f"{pack['stability']['decision_mix']['worst_shift']}.",
        f"Override rate: "
        f"{pack['stability']['overrides']['override_rate']:.1%} "
        f"({pack['stability']['overrides']['n_overridden']} overrides).",
        "",
        "## Fairness",
        "",
    ]
    for check in pack["fairness"]:
        metric = check.get("air", check.get("eod"))
        name = "AIR" if "air" in check else "EOD"
        lines.append(
            f"- {check['attribute']}: {name} = {metric} "
            f"({check['flag']}).")
    ae = pack["post_issue"]["actual_to_expected"]
    lines += [
        "",
        "## Post-issue experience",
        "",
        f"Actual-to-expected claims: {ae['ae_ratio']} "
        f"({ae['observed_claims']} observed vs {ae['expected_claims']} "
        f"expected, {ae['flag']}).",
        "Lapse by decision: " + ", ".join(
            f"{k} {v['lapse_rate']:.1%} (n={v['n']})"
            for k, v in pack["post_issue"]["lapse_by_decision"].items()),
        "",
        "## Findings",
        "",
    ]
    if pack["findings"]:
        lines += [f"- {f}" for f in pack["findings"]]
    else:
        lines.append("- None. All checks within thresholds.")
    return "\n".join(lines) + "\n"


def render_json(pack: dict) -> str:
    return json.dumps(pack, indent=2, sort_keys=True)
