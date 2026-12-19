from mcp_core.app_experience import (
    Claim, GuardrailPolicy, ToolSpec, accessibility_check, contrast_ratio,
    performance_budget, run_workflow, validate_claims,
)

TOOLS = {
    "search_docs": ToolSpec("search_docs"),
    "draft_answer": ToolSpec("draft_answer"),
    "save_draft": ToolSpec("save_draft", side_effecting=True),
}
POLICY = GuardrailPolicy(allowed_tools=set(TOOLS), max_steps=3)
CITED = [Claim("The clause limits liability.", ["doc-1"])]


def test_happy_path_answered():
    result = run_workflow(["search_docs", "draft_answer"], TOOLS, POLICY, CITED, {"doc-1"})
    assert result.status == "answered"
    assert len(result.claims) == 1


def test_uncited_claim_falls_back():
    result = run_workflow(["search_docs"], TOOLS, POLICY,
                          [Claim("Unsupported.", [])], {"doc-1"})
    assert result.status == "fallback"
    assert result.claims == []


def test_unknown_citation_falls_back():
    result = run_workflow(["search_docs"], TOOLS, POLICY,
                          [Claim("Wrong source.", ["doc-99"])], {"doc-1"})
    assert result.status == "fallback"


def test_write_tool_needs_approval():
    result = run_workflow(["save_draft"], TOOLS, POLICY, CITED, {"doc-1"})
    assert result.status == "blocked"
    assert result.audit[-1]["verdict"] == "needs_approval"


def test_approved_write_allowed():
    result = run_workflow(["save_draft"], TOOLS, POLICY, CITED, {"doc-1"}, approved=True)
    assert result.status == "answered"


def test_tool_not_in_allow_list_denied():
    result = run_workflow(["delete_all"], TOOLS, POLICY, CITED, {"doc-1"})
    assert result.status == "blocked"
    assert "not in allow-list" in result.audit[-1]["verdict"]


def test_step_budget_enforced():
    plan = ["search_docs", "draft_answer", "search_docs", "draft_answer"]
    result = run_workflow(plan, TOOLS, POLICY, CITED, {"doc-1"})
    assert result.status == "blocked"
    assert "step budget" in result.audit[-1]["verdict"]


def test_validate_claims_splits():
    supported, unsupported = validate_claims(
        CITED + [Claim("No cite.", [])], {"doc-1"})
    assert len(supported) == 1 and len(unsupported) == 1


def test_contrast_black_on_white_is_21():
    assert abs(contrast_ratio((0, 0, 0), (255, 255, 255)) - 21.0) < 0.1


def test_accessibility_flags_missing_label_and_low_contrast():
    violations = accessibility_check([
        {"id": "send", "interactive": True, "label": "  "},
        {"id": "hint", "fg": (200, 200, 200), "bg": (255, 255, 255)},
        {"id": "ok", "interactive": True, "label": "Send",
         "fg": (0, 0, 0), "bg": (255, 255, 255)},
    ])
    assert len(violations) == 2


def test_performance_budget():
    assert performance_budget(300, 500) == []
    assert len(performance_budget(410, 900)) == 2
