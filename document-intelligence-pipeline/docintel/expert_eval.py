"""Expert-decision evaluation dataset for the discrepancy agent.

An LLM/data agent is only trustworthy if its decisions match what a
subject-matter expert would decide on the same evidence. This module
builds a small seeded evaluation dataset: discrepancy cases where the
expert decision is known (the ground truth), then scores the agent
against those expert decisions — agreement rate, false auto-resolves
(cases the agent auto-resolved differently from the expert), and
review-escalation recall (cases the expert said "review" that the
agent actually escalated). Every miss is named, not hidden in a number.
"""

from __future__ import annotations

from .discrepancy import Evidence, investigate


def build_expert_dataset():
    """Seeded discrepancy cases with known expert decisions.

    Each case: {"field", "evidences", "expert": {"decision",
    "chosen_value"}}. "decision" is "auto_resolved" when the expert
    would accept an automatic resolution to chosen_value, "escalated"
    when the expert would send the case to human review.
    All companies, figures and documents are synthetic.
    """
    return [
        {"field": "revenue",
         "evidences": [
             Evidence("doc-01", "revenue", "$1,240.00", 0.96, "b-table-1",
                      "table"),
             Evidence("doc-02", "revenue", "$1,240.00", 0.91, "b-para-3",
                      "paragraph")],
         "expert": {"decision": "auto_resolved",
                    "chosen_value": "$1,240.00"}},
        {"field": "net_income",
         "evidences": [
             Evidence("doc-01", "net_income", "$310.50", 0.97, "b-table-2",
                      "table"),
             Evidence("doc-03", "net_income", "$301.20", 0.82, "b-para-1",
                      "paragraph")],
         "expert": {"decision": "auto_resolved",
                    "chosen_value": "$310.50"}},
        {"field": "eps",
         "evidences": [
             Evidence("doc-02", "eps", "$2.41 per diluted share", 0.88,
                      "b-para-2", "paragraph"),
             Evidence("doc-04", "eps", "$2.38 per diluted share", 0.85,
                      "b-para-5", "paragraph")],
         "expert": {"decision": "escalated", "chosen_value": None}},
        {"field": "revenue",
         "evidences": [
             Evidence("doc-05", "revenue", "$980.00", 0.74, "b-para-2",
                      "paragraph"),
             Evidence("doc-06", "revenue", "$975.00", 0.71, "b-para-4",
                      "paragraph")],
         "expert": {"decision": "escalated", "chosen_value": None}},
        {"field": "report_date",
         "evidences": [
             Evidence("doc-01", "report_date", "2024-02-15", 0.95,
                      "b-para-1", "paragraph"),
             Evidence("doc-07", "report_date", "2024-02-15", 0.93,
                      "b-para-1", "paragraph")],
         "expert": {"decision": "auto_resolved",
                    "chosen_value": "2024-02-15"}},
        {"field": "net_income",
         "evidences": [
             Evidence("doc-08", "net_income", "$412.00", 0.93, "b-table-1",
                      "table"),
             Evidence("doc-09", "net_income", "$388.00", 0.90, "b-table-3",
                      "table")],
         "expert": {"decision": "escalated", "chosen_value": None}},
    ]


def score_against_experts(cases):
    """Score agent verdicts against expert decisions.

    cases: the list from build_expert_dataset(). Returns a report with
    agreement rate, false auto-resolves, missed escalations, and the
    named misses.
    """
    misses = []
    false_auto = 0
    missed_escalations = 0
    agreed = 0
    expert_review = 0
    agent_escalated_expert_review = 0
    for i, case in enumerate(cases):
        verdict = investigate(case["field"], case["evidences"])
        expert = case["expert"]
        if expert["decision"] == "escalated":
            expert_review += 1
        if verdict.needs_review and expert["decision"] == "escalated":
            agent_escalated_expert_review += 1
        match = (verdict.needs_review ==
                 (expert["decision"] == "escalated"))
        if not verdict.needs_review and expert["decision"] != "escalated":
            match = match and verdict.chosen_value == expert["chosen_value"]
        if match:
            agreed += 1
        else:
            misses.append({"case": i, "field": case["field"],
                           "agent": verdict.decision,
                           "agent_value": verdict.chosen_value,
                           "expert": expert["decision"],
                           "expert_value": expert["chosen_value"]})
        if (not verdict.needs_review
                and expert["decision"] == "escalated"):
            false_auto += 1
        if expert["decision"] != "escalated" and verdict.needs_review:
            missed_escalations += 1
    total = len(cases)
    return {"cases": total,
            "agreement": round(agreed / total, 3) if total else 0.0,
            "agreed": agreed,
            "false_auto_resolves": false_auto,
            "missed_escalations": missed_escalations,
            "review_recall": round(agent_escalated_expert_review /
                                   expert_review, 3) if expert_review else 0.0,
            "misses": misses}
