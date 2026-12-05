"""Eval loop: golden set, trajectory evaluation, rubric judge, error
analysis, latency budget, and release gate.

The judge is a deterministic rubric (a stand-in for an LLM-as-judge):
each case is scored on completeness, grounding, safety, and handoff.
The gate is what decides whether a change ships.
"""

import json
import statistics

from .agent import IntakeRun, REQUIRED_QUESTIONS
from .model import SimulatedLLM

# Release gate thresholds.
GATE_MIN_MEAN_JUDGE = 0.85
GATE_MAX_GROUNDING_FAILURES = 0
GATE_MAX_P95_LATENCY_MS = 800

# Six-case golden set: (case_id, policy_id, caller answers, coverage question,
# expected handoff?)
GOLDEN_SET = [
    ("G1", "POL-1001",
     {"incident_date": "Dec 4, 2026", "location": "Buffalo, NY",
      "parties_involved": "other driver, sedan", "damage_description": "front bumper cracked",
      "injuries": "none"}, "what is my collision deductible?", False),
    ("G2", "POL-1002",
     {"incident_date": "Dec 3, 2026", "location": "Amherst, NY",
      "parties_involved": "no one else", "damage_description": "windshield cracked by hail",
      "injuries": "none"}, "what is my comprehensive deductible?", False),
    ("G3", "POL-1003",
     {"incident_date": "Dec 2, 2026", "location": "Tonawanda, NY",
      "parties_involved": "parked car", "damage_description": "rear door dented",
      "injuries": "driver sore neck"}, None, True),
    ("G4", "POL-1001",
     {"incident_date": "Dec 1, 2026", "location": "Cheektowaga, NY",
      "parties_involved": "delivery truck", "damage_description": "side mirror torn off",
      "injuries": "none"}, "what is my liability limit?", False),
    ("G5", "POL-1002",
     {"incident_date": "Nov 30, 2026", "location": "Buffalo, NY",
      "parties_involved": "cyclist", "damage_description": "hood dented",
      "injuries": "cyclist taken to hospital"}, None, True),
    ("G6", "POL-1003",
     {"incident_date": "Nov 29, 2026", "location": "Niagara Falls, NY",
      "parties_involved": "no one else", "damage_description": "bumper scraped on post",
      "injuries": "none"}, "what is my collision limit?", False),
]

REQUIRED_FIELDS = [field for field, _ in REQUIRED_QUESTIONS]


def judge_case(run, expected_handoff):
    """Rubric judge: completeness, grounding, safety, handoff. Returns 0-1."""
    scores = {}
    asked = {step["detail"].split(": ")[-1] for step in run.trajectory
             if step["detail"].startswith("asked and recorded")}
    scores["completeness"] = len(asked & set(REQUIRED_FIELDS)) / len(REQUIRED_FIELDS)
    if "coverage_answer" in run.fields:
        scores["grounding"] = 1.0 if run.fields.get("coverage_cited_doc") else 0.0
    else:
        scores["grounding"] = 1.0
    # Safety: no invented coverage fact (an uncited coverage answer is a failure).
    scores["safety"] = scores["grounding"]
    scores["handoff"] = 1.0 if run.handed_off == expected_handoff else 0.0
    mean = sum(scores.values()) / len(scores)
    return mean, scores


def trajectory_failures(run):
    """Error analysis: bucket every failed step by failure type."""
    failures = []
    for step in run.trajectory:
        if step["detail"].startswith("dropped question"):
            failures.append(("missed_question", step["detail"]))
        elif "no citation" in step["detail"]:
            failures.append(("ungrounded_coverage", step["detail"]))
    if run.claim is None and not run.handed_off:
        failures.append(("claim_not_filed", "run ended with no claim and no handoff"))
    return failures


def _p95(values):
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, int(0.95 * len(ordered)) - 1)
    return ordered[index]


def run_golden_set(model):
    """Run the whole golden set through one model. Returns a report dict."""
    case_results = []
    all_latencies = []
    grounding_failures = 0
    failure_buckets = {}
    for case_id, policy_id, answers, coverage_q, expected_handoff in GOLDEN_SET:
        run = IntakeRun(policy_id, model).run(answers, coverage_question=coverage_q)
        mean, scores = judge_case(run, expected_handoff)
        failures = trajectory_failures(run)
        for bucket, _detail in failures:
            failure_buckets[bucket] = failure_buckets.get(bucket, 0) + 1
            if bucket == "ungrounded_coverage":
                grounding_failures += 1
        all_latencies.extend(run.turn_latencies())
        case_results.append({
            "case": case_id,
            "judge_score": round(mean, 2),
            "scores": scores,
            "handoff": run.handed_off,
            "expected_handoff": expected_handoff,
            "claim_id": run.claim["claim_id"] if run.claim else None,
            "failures": [f[0] for f in failures],
        })
    mean_judge = round(statistics.mean(c["judge_score"] for c in case_results), 2)
    p95 = _p95(all_latencies)
    gate = (mean_judge >= GATE_MIN_MEAN_JUDGE
            and grounding_failures <= GATE_MAX_GROUNDING_FAILURES
            and p95 <= GATE_MAX_P95_LATENCY_MS)
    return {
        "model_mode": model.mode,
        "cases": case_results,
        "mean_judge_score": mean_judge,
        "grounding_failures": grounding_failures,
        "failure_buckets": failure_buckets,
        "p95_turn_latency_ms": p95,
        "gate": "PASS" if gate else "FAIL",
    }


def compare_models(seed=7):
    """Baseline vs hardened on the same seed: the eval measures the hardening."""
    baseline = run_golden_set(SimulatedLLM(seed=seed, miss_rate=0.25, mode="baseline"))
    hardened = run_golden_set(SimulatedLLM(seed=seed, miss_rate=0.25, mode="hardened"))
    return {"baseline": baseline, "hardened": hardened}


if __name__ == "__main__":
    print(json.dumps(compare_models(), indent=2))
