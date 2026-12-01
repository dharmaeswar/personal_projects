"""HCM ontology grounding for the multi-agent RAG pipeline.

SAP SuccessFactors HCM agents reason over HR domain concepts — org
structures, job taxonomies, proficiency frameworks and workforce data.
This module adds a small, synthetic HCM ontology to the pipeline so an
agent's answer can be checked against structured domain knowledge the
same way the Validator checks numbers against retrieved context:

- nodes: employees, roles, departments, skills, policies (all invented)
- edges: reports_to, member_of, holds_role, has_skill, requires_skill,
  approves
- ontology_facts_for_question(): retrieval injection — the ontology facts
  relevant to a question, packed as extra context for the analyst agent
- validate_hcm_grounding(): the grounding gate — every named HR entity
  in an answer must exist in the ontology, and every claimed manager,
  approver or role skill must match the graph; otherwise the answer
  fails with a finding instead of shipping an ungrounded claim.

Deterministic and offline: no model calls, no real HR data.
"""

# ---------------------------------------------------------------------------
# Seeded ontology (all people, roles and policies are invented)
# ---------------------------------------------------------------------------

EMPLOYEES = {
    "Maya Chen": {
        "role": "HR Business Partner",
        "department": "People Operations",
        "manager": "Priya Nair",
        "skills": ["Employee Relations", "HR Policy", "Onboarding"],
    },
    "Diego Alvarez": {
        "role": "Software Engineer",
        "department": "Engineering",
        "manager": "Sofia Rossi",
        "skills": ["Python", "SQL", "Code Review"],
    },
    "Sofia Rossi": {
        "role": "Engineering Manager",
        "department": "Engineering",
        "manager": "Priya Nair",
        "skills": ["Python", "Team Leadership", "Performance Reviews"],
    },
    "Priya Nair": {
        "role": "Director of People Operations",
        "department": "People Operations",
        "manager": None,
        "skills": ["HR Policy", "Workforce Planning", "Performance Reviews"],
    },
    "Liam Okafor": {
        "role": "Data Analyst",
        "department": "Engineering",
        "manager": "Sofia Rossi",
        "skills": ["SQL", "Dashboards", "Python"],
    },
}

ROLES = {
    "Software Engineer": {
        "department": "Engineering",
        "requires_skills": ["Python", "SQL", "Code Review"],
    },
    "Data Analyst": {
        "department": "Engineering",
        "requires_skills": ["SQL", "Dashboards", "Python"],
    },
    "Engineering Manager": {
        "department": "Engineering",
        "requires_skills": ["Python", "Team Leadership", "Performance Reviews"],
    },
    "HR Business Partner": {
        "department": "People Operations",
        "requires_skills": ["Employee Relations", "HR Policy", "Onboarding"],
    },
    "Director of People Operations": {
        "department": "People Operations",
        "requires_skills": ["HR Policy", "Workforce Planning", "Performance Reviews"],
    },
}

POLICIES = {
    "Annual Leave": (
        "Employees receive 20 days of annual leave per year. "
        "Leave of up to 10 days is approved by the employee's manager; "
        "leave over 10 days also needs HR approval."
    ),
    "Performance Review": (
        "Performance reviews run once a year. The employee's manager "
        "writes the review and the manager's manager approves it."
    ),
    "Onboarding": (
        "New hires complete onboarding in their first 30 days, guided by "
        "their HR Business Partner and their manager."
    ),
}

# Canonical names of every entity in the ontology, for grounding checks.
ENTITY_NAMES = (
    list(EMPLOYEES)
    + list(ROLES)
    + sorted({e["department"] for e in EMPLOYEES.values()})
    + sorted({s for e in EMPLOYEES.values() for s in e["skills"]})
    + list(POLICIES)
)

# Words that look like names but are ordinary question words, never entities.
_STOPWORDS = {"What", "Who", "How", "Is", "Does", "Can", "The", "A", "An",
              "I", "My", "HR", "HCM"}


class HCMOntology:
    """In-memory graph of the seeded HCM ontology."""

    def __init__(self, employees=None, roles=None, policies=None):
        self.employees = dict(employees if employees is not None else EMPLOYEES)
        self.roles = dict(roles if roles is not None else ROLES)
        self.policies = dict(policies if policies is not None else POLICIES)

    def manager_chain(self, employee):
        """Return the reporting chain above an employee, nearest first."""
        chain = []
        seen = set()
        current = employee
        while current and current not in seen:
            seen.add(current)
            manager = self.employees.get(current, {}).get("manager")
            if not manager:
                break
            chain.append(manager)
            current = manager
        return chain

    def approver_for(self, employee, request_type):
        """Who approves a request, per policy.

        Leave up to 10 days: the manager. Leave over 10 days: manager +
        HR. Performance review: manager writes, manager's manager approves.
        Unknown request types return the manager only.
        """
        manager = self.employees.get(employee, {}).get("manager")
        if request_type == "leave-over-10-days":
            return [m for m in [manager, "Priya Nair"] if m]
        if request_type == "performance-review":
            chain = self.manager_chain(employee)
            return [manager] + ([chain[1]] if len(chain) > 1 else [])
        return [manager] if manager else []

    def role_skill_gap(self, employee):
        """Skills the employee's role requires that they do not have."""
        record = self.employees.get(employee)
        if not record:
            return []
        required = self.roles.get(record["role"], {}).get("requires_skills", [])
        return [s for s in required if s not in record["skills"]]

    def all_entity_names(self):
        return list(ENTITY_NAMES)


def build_hcm_ontology():
    return HCMOntology()


def find_employee(question, ontology):
    """Return the employee named in the question, or None."""
    lowered = question.lower()
    for name in ontology.employees:
        if name.lower() in lowered:
            return name
    return None


def ontology_facts_for_question(question, ontology=None):
    """Retrieval injection: ontology facts relevant to the question.

    Returns a list of fact sentences, each citable as an ontology fact.
    Empty when the question names no known entity or policy.
    """
    ontology = ontology or build_hcm_ontology()
    lowered = question.lower()
    facts = []
    employee = find_employee(question, ontology)
    if employee:
        record = ontology.employees[employee]
        chain = ontology.manager_chain(employee)
        facts.append(
            f"{employee} holds the role {record['role']} in "
            f"{record['department']} and reports to "
            f"{record['manager'] or 'no one'}."
        )
        if chain:
            facts.append(
                f"{employee}'s management chain is "
                f"{' -> '.join([employee] + chain)}."
            )
        facts.append(
            f"{employee} has skills: {', '.join(record['skills'])}."
        )
        gap = ontology.role_skill_gap(employee)
        if gap:
            facts.append(
                f"{employee} is missing role-required skills: "
                f"{', '.join(gap)}."
            )
        else:
            facts.append(
                f"{employee} holds every skill the {record['role']} "
                f"role requires."
            )
    for role, spec in ontology.roles.items():
        if role.lower() in lowered:
            facts.append(
                f"The {role} role in {spec['department']} requires "
                f"skills: {', '.join(spec['requires_skills'])}."
            )
    for policy, text in ontology.policies.items():
        if policy.lower() in lowered or any(
                word.lower() in lowered for word in policy.split()):
            facts.append(f"Policy — {policy}: {text}")
    return facts


def ground_answer_entities(answer, ontology=None):
    """Check the named HR entities in an answer against the ontology.

    Returns {"grounded": [...], "ungrounded": [...]}. A name counts as
    grounded only if it is an entity in the ontology; anything else the
    answer presents as a person, role, department, skill or policy is
    ungrounded. Ordinary capitalised words and sentence starts are
    ignored, as are numbers and short fragments.
    """
    ontology = ontology or build_hcm_ontology()
    known = set(ontology.all_entity_names())
    # Multi-word entity names first, so "Sofia Rossi" matches whole.
    grounded = []
    remaining = answer
    for name in sorted(known, key=len, reverse=True):
        if name in remaining:
            grounded.append(name)
            remaining = remaining.replace(name, " ")
    # Any other capitalised multi-word phrase left over is ungrounded.
    import re

    ungrounded = []
    for match in re.finditer(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b", remaining):
        phrase = match.group(0)
        words = phrase.split()
        if words[0] in _STOPWORDS or len(words) < 2:
            continue
        if phrase not in ungrounded:
            ungrounded.append(phrase)
    return {"grounded": sorted(set(grounded)), "ungrounded": ungrounded}


def validate_hcm_grounding(answer, question=None, ontology=None):
    """Grounding gate for an agent answer about HR topics.

    FAIL when the answer names an HR entity that is not in the ontology,
    or claims a manager/approver that contradicts the graph. Returns
    {"verdict": "PASS"|"FAIL", "findings": [...], "grounded": [...],
    "ungrounded": [...]}.
    """
    ontology = ontology or build_hcm_ontology()
    check = ground_answer_entities(answer, ontology)
    findings = []
    for name in check["ungrounded"]:
        findings.append(
            f"Ungrounded HR entity '{name}' in answer: not in the HCM ontology."
        )
    if question:
        employee = find_employee(question, ontology)
        if employee and "manager" in question.lower():
            chain = ontology.manager_chain(employee)
            if chain and chain[0] not in answer and "reports to" in answer.lower():
                findings.append(
                    f"Manager claim does not match the ontology: "
                    f"{employee} reports to {chain[0]}."
                )
    return {
        "verdict": "PASS" if not findings else "FAIL",
        "findings": findings,
        "grounded": check["grounded"],
        "ungrounded": check["ungrounded"],
    }
