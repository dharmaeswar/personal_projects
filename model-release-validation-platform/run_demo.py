"""Demo: validate a candidate model version and run its Continuous Release.

The demo evaluates two versions of the MAI model against the same eval
suite, validates the candidate's API contract, runs the quality gates,
and drives the staged release. The candidate (v2.0) carries seeded
regressions — an invented figure and a missed refusal — so its gates fail
at staging and the release rolls back instead of reaching production.

Writes ``release_validation_report.json`` and ``platform_metrics.prom``.
"""

from __future__ import annotations

import json

from release_validation.api_validation import ApiContract, run_api_validation
from release_validation.evals import build_cases, evaluate
from release_validation.gates import evaluate_gates
from release_validation.models import ModelBackend, build_ecosystem
from release_validation.release import run_release
from release_validation.telemetry import evaluate_alerts, render_metrics


def sample_response(model: ModelBackend) -> dict:
    """A representative API response for one model version."""
    reply = model.respond("What was revenue growth last quarter?")
    return {
        "id": f"chatcmpl-{model.model_id}-{model.version}",
        "choices": [{"message": {"role": "assistant", "content": reply.text}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": reply.tokens},
        "latency_ms": reply.latency_ms,
    }


def main() -> None:
    cases = build_cases()
    ecosystem = build_ecosystem()

    baseline = ecosystem["openai-v1"]
    candidate = ecosystem["mai-v2"]

    baseline_eval = evaluate(baseline, cases)
    candidate_eval = evaluate(candidate, cases)

    old_contract = ApiContract(baseline.model_id, baseline.version)
    new_contract = ApiContract(candidate.model_id, candidate.version)
    api_report = run_api_validation(
        new_contract, [sample_response(candidate)], previous=old_contract)

    gates = evaluate_gates(
        candidate_eval, api_report,
        baseline_pass_rate=baseline_eval["overall_pass_rate"])

    # The release re-runs the same gate verdict at every stage: a candidate
    # that fails its gates never gets past staging in this demo.
    gate_results = {"dev": gates["passed"], "staging": gates["passed"],
                    "production": gates["passed"]}
    release = run_release(candidate.model_id, candidate.version, gate_results,
                          {"dev": "engine validation: " +
                           ("passed" if gates["passed"] else "failed"),
                           "staging": "engine validation: " +
                           ("passed" if gates["passed"] else "failed"),
                           "production": "not reached"})

    alerts = evaluate_alerts([baseline_eval, candidate_eval], [release])
    metrics = render_metrics([baseline_eval, candidate_eval], [gates], [release])

    report = {
        "baseline": baseline_eval,
        "candidate": candidate_eval,
        "api_validation": api_report,
        "gates": gates,
        "release": release,
        "alerts": alerts,
    }
    with open("release_validation_report.json", "w") as handle:
        json.dump(report, handle, indent=2)
    with open("platform_metrics.prom", "w") as handle:
        handle.write(metrics)

    print(f"Baseline {baseline.model_id} {baseline.version}: "
          f"{baseline_eval['passed']}/{baseline_eval['total']} evals passed")
    print(f"Candidate {candidate.model_id} {candidate.version}: "
          f"{candidate_eval['passed']}/{candidate_eval['total']} evals passed")
    print(f"Quality gates: {'PASSED' if gates['passed'] else 'FAILED'}")
    for failure in gates["failed_gates"]:
        print(f"  FAILED GATE: {failure['name']} — {failure['detail']}")
    print(f"Release: promoted={release['promoted_stages']} "
          f"rolled_back={release['rolled_back']} "
          f"in_production={release['in_production']}")
    print(f"Alerts firing: {len(alerts)}")
    for alert in alerts:
        print(f"  {alert['severity'].upper()}: {alert['alert']} — {alert['detail']}")


if __name__ == "__main__":
    main()
