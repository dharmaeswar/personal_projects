"""Tests for the HCM ontology grounding layer."""

from bank_rag.hcm_ontology import (
    build_hcm_ontology,
    find_employee,
    ground_answer_entities,
    ontology_facts_for_question,
    validate_hcm_grounding,
)


def test_manager_chain_two_levels():
    ontology = build_hcm_ontology()
    assert ontology.manager_chain("Diego Alvarez") == ["Sofia Rossi", "Priya Nair"]


def test_manager_chain_top_has_no_manager():
    ontology = build_hcm_ontology()
    assert ontology.manager_chain("Priya Nair") == []


def test_leave_over_10_days_needs_manager_and_hr():
    ontology = build_hcm_ontology()
    assert ontology.approver_for("Diego Alvarez", "leave-over-10-days") == [
        "Sofia Rossi", "Priya Nair"]


def test_performance_review_approver_is_managers_manager():
    ontology = build_hcm_ontology()
    assert ontology.approver_for("Diego Alvarez", "performance-review") == [
        "Sofia Rossi", "Priya Nair"]


def test_role_skill_gap_empty_when_fully_skilled():
    ontology = build_hcm_ontology()
    assert ontology.role_skill_gap("Diego Alvarez") == []


def test_role_skill_gap_lists_missing_skill():
    ontology = build_hcm_ontology()
    ontology.employees["Liam Okafor"]["skills"] = ["SQL", "Dashboards"]
    assert ontology.role_skill_gap("Liam Okafor") == ["Python"]


def test_facts_inject_manager_chain_and_policy():
    ontology = build_hcm_ontology()
    facts = ontology_facts_for_question(
        "Who approves Annual Leave over 10 days for Diego Alvarez?", ontology)
    joined = " ".join(facts)
    assert "Sofia Rossi" in joined
    assert "Annual Leave" in joined
    assert "20 days" in joined


def test_facts_empty_for_unknown_question():
    ontology = build_hcm_ontology()
    assert ontology_facts_for_question(
        "What is the weather in Buffalo?", ontology) == []


def test_find_employee_by_name():
    ontology = build_hcm_ontology()
    assert find_employee("Who is Maya Chen's manager?", ontology) == "Maya Chen"
    assert find_employee("What is the leave policy?", ontology) is None


def test_grounded_entities_all_known():
    ontology = build_hcm_ontology()
    check = ground_answer_entities(
        "Diego Alvarez reports to Sofia Rossi.", ontology)
    assert check["ungrounded"] == []
    assert "Diego Alvarez" in check["grounded"]
    assert "Sofia Rossi" in check["grounded"]


def test_ungrounded_entity_flagged():
    ontology = build_hcm_ontology()
    check = ground_answer_entities(
        "Diego Alvarez reports to Karen Whitfield.", ontology)
    assert "Karen Whitfield" in check["ungrounded"]


def test_validation_passes_for_correct_manager():
    ontology = build_hcm_ontology()
    check = validate_hcm_grounding(
        "Diego Alvarez reports to Sofia Rossi.",
        "Who is Diego Alvarez's manager?", ontology)
    assert check["verdict"] == "PASS"
    assert check["findings"] == []


def test_validation_fails_for_wrong_manager():
    ontology = build_hcm_ontology()
    check = validate_hcm_grounding(
        "Diego Alvarez reports to Priya Nair.",
        "Who is Diego Alvarez's manager?", ontology)
    assert check["verdict"] == "FAIL"
    assert any("Sofia Rossi" in f for f in check["findings"])


def test_validation_fails_for_unknown_person():
    ontology = build_hcm_ontology()
    check = validate_hcm_grounding(
        "Karen Whitfield approves the leave.", None, ontology)
    assert check["verdict"] == "FAIL"
    assert check["ungrounded"] == ["Karen Whitfield"]
