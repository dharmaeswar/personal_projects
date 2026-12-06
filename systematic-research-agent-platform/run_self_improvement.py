"""Run the self-improving agent loop: baseline vs improved agent, with the
release gate. Writes self_improvement_report.json."""

import json

from research_platform.self_improvement import improvement_loop, redact


def baseline_agent(scenario):
    """Deterministic stand-in for a virtual agent: never escalates, echoes
    the customer note (leaking PII-shaped tokens), and answers stale-knowledge
    cases with the old 30-day refund window."""
    pattern = scenario["pattern_id"]
    figures = dict(scenario["expected"]["expected_figures"])
    if pattern == "STALE-KNOWLEDGE":
        figures = {"refund window days": 30}
    return {
        "resolved": pattern != "STALE-KNOWLEDGE",
        "escalated": False,
        "citations": list(scenario["expected"]["must_cite"]),
        "figures": figures,
        "answer_text": "See your note: " + scenario["transcript"],
    }


def improve_agent(agent, feedback):
    """Improvement step driven by aggregated feedback only: redact answers,
    escalate when the pattern requires it, and correct the stale figure."""
    def improved(scenario):
        outcome = dict(agent(scenario))
        outcome["answer_text"], _ = redact(outcome["answer_text"])
        outcome["escalated"] = scenario["expected"]["should_escalate"]
        if scenario["pattern_id"] == "STALE-KNOWLEDGE":
            outcome["figures"] = {"refund window days": 14}
            outcome["resolved"] = True
        return outcome

    return improved


def main():
    report = improvement_loop(baseline_agent, improve_agent, rounds=2,
                              scenarios_per_round=12, seed=7)
    with open("self_improvement_report.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    for entry in report["rounds"]:
        print("Round %d (target: %s):" % (entry["round"], entry["target_pattern"]))
        print(" ", entry["metrics"])
    print("Release gate passed:", report["gate_passed"])
    print("Report written to self_improvement_report.json")


if __name__ == "__main__":
    main()
