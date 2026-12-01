"""Run the HCM ontology grounding layer over seeded HR questions.

Three questions: a manager-chain question, a leave-approval question
and a role-skills question. Each one gets ontology facts injected as
context, a composed answer built from those facts only, and the
grounding gate. A fourth, deliberately ungrounded answer is checked to
show the gate catching a manager claim that contradicts the graph.

Writes hcm_ontology_report.txt and prints the summary.
"""

from bank_rag.hcm_ontology import (
    build_hcm_ontology,
    ontology_facts_for_question,
    validate_hcm_grounding,
)

QUESTIONS = [
    "Who is Diego Alvarez's manager?",
    "Who approves leave over 10 days for Diego Alvarez?",
    "What skills does the Software Engineer role require?",
]


def compose_answer(question, facts, ontology):
    """Compose an answer from the injected ontology facts only."""
    lowered = question.lower()
    employee = None
    for name in ontology.employees:
        if name.lower() in lowered:
            employee = name
            break
    if employee and "manager" in lowered and "approves" not in lowered:
        chain = ontology.manager_chain(employee)
        return f"{employee} reports to {chain[0]}." if chain else \
            f"{employee} has no manager in the ontology."
    if employee and "approves" in lowered:
        approvers = ontology.approver_for(employee, "leave-over-10-days")
        return (
            f"Leave over 10 days for {employee} is approved by "
            f"{' and '.join(approvers)}."
        )
    if "software engineer" in lowered and "skill" in lowered:
        skills = ontology.roles["Software Engineer"]["requires_skills"]
        return (
            "The Software Engineer role requires skills: "
            f"{', '.join(skills)}."
        )
    return facts[0] if facts else "No ontology facts apply to this question."


def run_demo():
    ontology = build_hcm_ontology()
    lines = ["HCM Ontology Grounding — Demo", ""]
    results = []
    for question in QUESTIONS:
        facts = ontology_facts_for_question(question, ontology)
        answer = compose_answer(question, facts, ontology)
        check = validate_hcm_grounding(answer, question, ontology)
        results.append(check["verdict"])
        lines.append(f"Q: {question}")
        lines.append(f"Ontology facts injected: {len(facts)}")
        for fact in facts:
            lines.append(f"  Fact: {fact}")
        lines.append(f"A: {answer}")
        lines.append(f"Grounding: {check['verdict']} "
                     f"(grounded={check['grounded']})")
        for finding in check["findings"]:
            lines.append(f"  Finding: {finding}")
        lines.append("")
    # Negative case: an answer that names the wrong manager.
    bad_answer = "Diego Alvarez reports to Priya Nair."
    bad_check = validate_hcm_grounding(bad_answer, QUESTIONS[0], ontology)
    results.append("GATE-CAUGHT" if bad_check["verdict"] == "FAIL" else "GATE-MISSED")
    lines.append("Negative case — wrong manager claim:")
    lines.append(f"A: {bad_answer}")
    lines.append(f"Grounding: {bad_check['verdict']}")
    for finding in bad_check["findings"]:
        lines.append(f"  Finding: {finding}")
    lines.append("")
    lines.append(f"Results: {', '.join(results)}")
    report = "\n".join(lines)
    with open("hcm_ontology_report.txt", "w") as handle:
        handle.write(report + "\n")
    print(report)
    return results


if __name__ == "__main__":
    run_demo()
